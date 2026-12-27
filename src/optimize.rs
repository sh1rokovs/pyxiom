//! Propose edits, prove equivalence, benchmark, and require explicit approval.
use crate::{frontend, ir, solver};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    fs,
    io::Write,
    path::Path,
    process::{Command, Stdio},
    time::Duration,
};

pub(crate) fn worker(request: Value) -> Result<Value, String> {
    let mut child = Command::new("python3.12")
        .args([
            "-I",
            "-S",
            "-c",
            concat!(
                include_str!("aggregation.py"),
                "\n",
                include_str!("optimizer.py")
            ),
        ])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| e.to_string())?;
    child
        .stdin
        .take()
        .unwrap()
        .write_all(request.to_string().as_bytes())
        .map_err(|e| e.to_string())?;
    let result = child.wait_with_output().map_err(|e| e.to_string())?;
    if !result.status.success() {
        return Err(String::from_utf8_lossy(&result.stderr).into_owned());
    }
    serde_json::from_slice(&result.stdout).map_err(|e| e.to_string())
}

pub(crate) fn samples(p: &ir::Program, inputs: Option<&Path>) -> Result<Vec<Value>, String> {
    let mut points = vec![];
    if let Some(path) = inputs {
        points =
            serde_json::from_slice::<Vec<[i64; 2]>>(&fs::read(path).map_err(|e| e.to_string())?)
                .map_err(|e| e.to_string())?;
        if points.len() > 1024 {
            return Err("At most 1024 input pairs".into());
        }
    } else {
        for a in [1, 10, 99, 100, 101, 999, 1000, 5000, 10001, 123456789] {
            for r in [0, 1, 5, 10, 33, 50, 99, 100] {
                points.push([a, r]);
            }
        }
    }
    let mut rows = vec![];
    for [a, r] in points {
        let v = p.replay([a.into(), r.into()]);
        if !ir::holds(&p.pre, &v) {
            if inputs.is_some() {
                return Err(format!("Outside requires: ({a},{r})"));
            }
            continue;
        }
        let path = p
            .properties
            .iter()
            .find(|prop| prop.path.guards.iter().all(|(c, b)| ir::holds(c, &v) == *b))
            .ok_or("No return path")?;
        let pair = path
            .outputs
            .iter()
            .map(|i| serde_json::from_str::<Value>(&v[*i].to_string()))
            .collect::<Result<Vec<_>, _>>()
            .map_err(|e| e.to_string())?;
        rows.push(json!([a, r, pair]));
    }
    if rows.is_empty() {
        return Err("No valid samples. Supply --inputs pairs.json".into());
    }
    Ok(rows)
}

pub fn optimize(
    file: &Path,
    name: &str,
    inputs: Option<&Path>,
    approve: Option<&str>,
    write: bool,
    timeout: u32,
) -> Result<Value, String> {
    if !file.is_file() || file.is_symlink() {
        return Err("Expected regular file".into());
    }
    if write && approve.is_none() {
        return Err("Expected --approve ID".into());
    }
    let raw = fs::read_to_string(file).map_err(|e| e.to_string())?;
    let source = raw.replace("\r\n", "\n");
    let program = frontend::with_module(&source, |m| m.lower_entry(name, false))
        .and_then(|r| r)
        .map_err(|e| format!("{e:?}"))?
        .0;
    let budget = Duration::from_millis(timeout.into());
    let proof = solver::prove(&program, budget);
    if proof["status"] != "PROVED" {
        return Err(format!("Baseline proof failed: {proof}"));
    }
    let revision = format!("{:x}", Sha256::digest(&raw));
    let samples = samples(&program, inputs)?;
    let options = worker(json!({"action":"candidates","source":source,"name":name}))?;
    let mut results = vec![];
    let mut best = None;
    let mut fastest = 1.0;
    for candidate in options["items"]
        .as_array()
        .ok_or("Invalid candidate list")?
    {
        let text = candidate["source"].as_str().ok_or("Invalid source")?;
        let output = if raw.contains("\r\n") {
            text.replace('\n', "\r\n")
        } else {
            text.to_string()
        };
        let id = format!(
            "{:x}",
            Sha256::digest(format!("{revision}\0{name}\0{output}"))
        );
        if approve.is_some_and(|expected| expected != id) {
            continue;
        }
        let check = solver::compare::compare(&source, text, None, budget);
        let mut trial = json!({"changes":candidate["changes"],"proof":check["status"]});
        if check["status"] == "EQUIVALENT" {
            let timing = worker(
                json!({"action":"measure","source":source,"candidate":text,"name":name,"samples":samples}),
            )?;
            let speed = timing["speedup"].as_f64().unwrap_or(0.);
            if timing["accepted"] == true && speed > fastest {
                fastest = speed;
                best = Some((id, output, candidate["diff"].clone(), timing.clone()));
            }
            trial["timing"] = timing;
        }
        results.push(trial);
    }
    if approve.is_some() && results.is_empty() {
        return Err("Unknown approval or stale file".into());
    }
    let Some((id, output, diff, timing)) = best else {
        if write {
            return Err("No verified repeatable speedup. File unchanged".into());
        }
        return Ok(
            json!({"status":"NO_OPTIMIZATION","revision":revision,"trials":results,"reason":options["reason"]}),
        );
    };
    if write {
        if fs::read_to_string(file).map_err(|e| e.to_string())? != raw {
            return Err("Stale file".into());
        }
        crate::answers::replace(file, &output)?;
    }
    Ok(
        json!({"status":if write{"APPLIED"}else{"REVIEW_REQUIRED"},"revision":revision,"id":id,"diff":diff,"timing":timing,"proof":"EQUIVALENT","trials":results}),
    )
}
