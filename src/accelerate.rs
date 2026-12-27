//! Rank entry points and compare alternatives without updating application code.
use crate::{
    frontend, ir, native,
    optimize::{samples, worker},
    solver,
};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    fs,
    path::{Path, PathBuf},
    time::{Duration, SystemTime, UNIX_EPOCH},
};

const LIMIT: Duration = Duration::from_secs(5);

struct Target {
    file: PathBuf,
    name: String,
    revision: String,
    score: f64,
    calls: Option<u64>,
    has_post: bool,
}

struct Workspace {
    path: PathBuf,
    temporary: bool,
}
impl Workspace {
    fn new(out: Option<&Path>) -> Result<Self, String> {
        let path = out.map(Path::to_owned).unwrap_or_else(|| {
            std::env::temp_dir().join(format!(
                "pyxiom-{}-{}",
                std::process::id(),
                SystemTime::now()
                    .duration_since(UNIX_EPOCH)
                    .unwrap_or_default()
                    .as_nanos()
            ))
        });
        let builder = fs::DirBuilder::new();
        #[cfg(unix)]
        let builder = {
            let mut builder = builder;
            use std::os::unix::fs::DirBuilderExt;
            builder.mode(0o700);
            builder
        };
        builder
            .create(&path)
            .map_err(|e| format!("Expected new output directory: {e}"))?;
        Ok(Self {
            path,
            temporary: out.is_none(),
        })
    }
}
impl Drop for Workspace {
    fn drop(&mut self) {
        if self.temporary {
            let _ = fs::remove_dir_all(&self.path);
        }
    }
}

fn prepare(
    source: &str,
    name: &str,
    inputs: Option<&Path>,
) -> Result<(ir::Program, Vec<Value>), String> {
    let p = frontend::with_module(source, |m| m.lower_entry(name, false))
        .and_then(|r| r)
        .map_err(|e| format!("{e:?}"))?
        .0;
    let proof = solver::prove(&p, LIMIT);
    if proof["status"] != "PROVED" {
        return Err(format!("Baseline: {}", proof["status"]));
    }
    let points = samples(&p, inputs)?;
    Ok((p, points))
}

fn analyze(
    files: &[PathBuf],
    t: &Target,
    inputs: Option<&Path>,
    dir: &Path,
    keep: bool,
) -> Result<Value, String> {
    let raw = fs::read_to_string(&t.file).map_err(|e| e.to_string())?;
    if format!("{:x}", Sha256::digest(&raw)) != t.revision {
        return Err("File changed after profiling".into());
    }
    let source = raw.replace("\r\n", "\n");
    let name = &t.name;
    let (program, points) = prepare(&source, name, inputs)?;
    fs::create_dir(dir).map_err(|e| e.to_string())?;
    let options = worker(json!({"action":"candidates","source":source,"name":name}))?;
    let mut variants = Vec::new();
    let mut rejected = Vec::new();
    for candidate in options["items"]
        .as_array()
        .ok_or("Invalid candidate list")?
    {
        let text = candidate["source"]
            .as_str()
            .ok_or("Expected Python source")?;
        let proof = solver::compare::compare(&source, text, None, LIMIT);
        if proof["status"] == "EQUIVALENT" {
            variants.push(candidate);
        } else {
            rejected.push(proof["status"].clone());
        }
    }
    let build = if !t.has_post {
        Err("Native build requires explicit ensures".into())
    } else {
        native::build_verified(&program, name, &dir.join("native"))
    };
    let library = build.as_ref().ok().map(|b| &b["module"]);
    let mut result = worker(
        json!({"action":"race","name":name,"source":source,"samples":points,"variants":variants,"library":library}),
    )?;
    if let Err(reason) = &build {
        result["native_error"] = json!(reason);
    }
    if library.is_some() && result["native_error"].is_null() {
        result["aggregations"] =
            crate::aggregate::find(files, &t.file, name, &raw, &points, dir, keep)
                .unwrap_or_else(|error| json!({"error": error}));
    }
    result["rejected"] = json!(rejected);
    result["file"] = json!(t.file);
    result["function"] = json!(name);
    result["revision"] = json!(t.revision);
    result["rank_score"] = json!(t.score);
    result["profile_calls"] = json!(t.calls);
    if keep {
        result["directory"] = json!(dir);
    }
    if let Some(i) = result["python_index"].as_u64() {
        let chosen = variants[i as usize];
        let text = chosen["source"].as_str().unwrap();
        let output = if raw.contains("\r\n") {
            text.replace('\n', "\r\n")
        } else {
            text.to_owned()
        };
        result["python_diff"] = chosen["diff"].clone();
        result["python_id"] = json!(format!(
            "{:x}",
            Sha256::digest(format!("{}\0{name}\0{output}", t.revision))
        ));
        if keep {
            fs::write(dir.join("optimized.py"), output).map_err(|e| e.to_string())?;
        }
    }
    Ok(result)
}

pub fn run(
    files: Vec<PathBuf>,
    profile: Option<&Path>,
    workload: Option<&Path>,
    inputs: Option<&Path>,
    out: Option<&Path>,
    top: usize,
) -> Result<Value, String> {
    let workspace = Workspace::new(out)?;
    let recorded = workspace.path.join("workload.prof");
    let profile = if let Some(script) = workload {
        if !script.is_file() {
            return Err("Expected a trusted Python workload file".into());
        }
        let status = crate::python()
            .args(["-m", "cProfile", "-o"])
            .arg(&recorded)
            .arg(crate::canonicalize(script).map_err(|e| e.to_string())?)
            .stdout(std::process::Stdio::null())
            .status()
            .map_err(|e| e.to_string())?;
        if !status.success() {
            return Err(format!("Workload failed with {status}"));
        }
        Some(recorded.as_path())
    } else {
        profile
    };
    let stats = profile
        .map(|path| worker(json!({"action":"profile","path":path})))
        .transpose()?;
    let mut ranked = vec![];
    let mut skipped = vec![];
    for file in &files {
        let raw = match fs::read_to_string(file) {
            Ok(r) => r,
            Err(e) => {
                skipped.push(json!({"file":file,"reason":e.to_string()}));
                continue;
            }
        };
        let revision = format!("{:x}", Sha256::digest(&raw));
        let source = raw.replace("\r\n", "\n");
        let targets = frontend::with_module(&source, |m| {
            m.targets()
                .into_iter()
                .map(|n| {
                    let line = m.definition(&n).unwrap().1;
                    let has_post = m.has_postconditions(&n);
                    (n, line, has_post)
                })
                .collect::<Vec<_>>()
        });
        let targets = match targets {
            Ok(v) if !v.is_empty() => v,
            other => {
                skipped.push(json!({"file":file,"reason":other.err().map_or("No payment entry".into(),|e|format!("{e:?}"))}));
                continue;
            }
        };
        for (name, line, has_post) in targets {
            let (score, calls) = if let Some(stats) = &stats {
                let full = crate::canonicalize(file).map_err(|e| e.to_string())?;
                let Some(row) = stats
                    .get(full.to_string_lossy().as_ref())
                    .and_then(|v| v.get(format!("{line}:{name}")))
                else {
                    skipped.push(json!({"file":file,"function":name,"reason":"Not in profile"}));
                    continue;
                };
                (row["cumulative_s"].as_f64().unwrap(), row["calls"].as_u64())
            } else {
                let cost = prepare(&source, &name, inputs).and_then(|(_, points)| {
                    worker(json!({"action":"cost","source":source,"name":name,"samples":points}))
                });
                match cost {
                    Ok(v) => (v["ns"].as_f64().ok_or("Missing timing")?, None),
                    Err(e) => {
                        skipped.push(json!({"file":file,"function":name,"reason":e}));
                        continue;
                    }
                }
            };
            ranked.push(Target {
                file: file.clone(),
                name,
                revision: revision.clone(),
                score,
                calls,
                has_post,
            });
        }
    }
    ranked.sort_by(|a, b| b.score.total_cmp(&a.score));
    let mut results = vec![];
    for (index, t) in ranked.iter().enumerate() {
        if results.len() == top {
            break;
        }
        let dir = workspace.path.join(format!("{:03}", index + 1));
        match analyze(&files, t, inputs, &dir, !workspace.temporary) {
            Ok(row) => results.push(row),
            Err(e) => skipped.push(json!({"file":t.file,"function":t.name,"reason":e})),
        }
    }
    // A caller can be unsupported as a scalar entry but successfully
    // rewritten as a reduction. Do not describe that file as skipped.
    skipped.retain(|entry| {
        entry.get("function").is_some()
            || !results.iter().any(|row| {
                row["aggregations"]["accepted"]
                    .as_array()
                    .is_some_and(|items| items.iter().any(|item| item["file"] == entry["file"]))
            })
    });
    let status = if results.is_empty() {
        "NO_TARGETS"
    } else if results.iter().all(|row| {
        row["choice"] == "original"
            && row["aggregations"]["accepted"]
                .as_array()
                .is_none_or(Vec::is_empty)
    }) {
        "NO_OPTIMIZATION"
    } else {
        "REVIEW_REQUIRED"
    };
    let report = json!({
        "status":status,
        "ranking":if stats.is_some(){"cumulative_s"}else{"sample_ns_per_call"},
        "ranked":ranked.len(),
        "results":results,
        "skipped":skipped
    });
    if !workspace.temporary {
        fs::write(workspace.path.join("report.json"), format!("{report:#}\n"))
            .map_err(|e| e.to_string())?;
    }
    Ok(report)
}
