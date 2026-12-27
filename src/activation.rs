//! One approved, reversible import-time binding per aggregation module.
use crate::answers::replace;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{fs, path::Path};

fn hash(bytes: impl AsRef<[u8]>) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

fn read(path: &Path) -> Result<Vec<u8>, String> {
    if !path.is_file() || path.is_symlink() {
        return Err(format!("Expected regular file: {}", path.display()));
    }
    fs::read(path).map_err(|e| e.to_string())
}

fn artifact(path: &Path) -> Result<Value, String> {
    let bytes = read(path)?;
    Ok(json!([
        crate::canonicalize(path).map_err(|e| e.to_string())?,
        hash(bytes)
    ]))
}

fn text<'a>(v: &'a Value, key: &str) -> Result<&'a str, String> {
    v[key].as_str().ok_or_else(|| format!("Invalid {key}"))
}

pub(crate) fn prepare(
    item: &Value,
    kernel: &Path,
    revision: &str,
    scalar: &str,
    output: &Path,
) -> Result<Value, String> {
    let caller = Path::new(text(item, "file")?);
    let library = output.with_file_name("native").join(crate::native::MODULE);
    let plan = json!({
        "caller":artifact(caller)?, "kernel":artifact(kernel)?,
        "library":artifact(&library)?, "wrapper":artifact(output)?,
        "function":item["function"], "scalar":scalar,
    });
    if plan["caller"][1] != item["revision"] || plan["kernel"][1] != revision {
        return Err("Sources changed during analysis".into());
    }
    let name = text(item, "function")?;
    let alias = text(item, "alias")?;
    let activation = include_str!("python/activation.py").replace("\r\n", "\n");
    let patch = format!(
        "\n\n{}\n{name} = _px_activate({name}, {alias}, {plan})\ndel _px_activate\n# pyxiom: end activation\n",
        activation
    );
    let shadow_patch = format!(
        "\n\n{}\n{}\n{name} = _px_shadow({name}, _px_activate({name}, {alias}, {plan}))\ndel _px_activate, _px_shadow\n# pyxiom: end activation\n",
        activation,
        include_str!("python/shadow.py").replace("\r\n", "\n")
    );
    let database = json!(
        crate::canonicalize(output)
            .map_err(|e| e.to_string())?
            .with_extension("rollout.sqlite3")
    );
    let minimum = &item["timing"]["rows"];
    let rollout_patch = format!(
        "\n\n{}\n{}\n{name} = _px_rollout({database}, {name}, _px_activate({name}, {alias}, {plan}), minimum={minimum})\ndel _px_activate, _px_rollout\n# pyxiom: end activation\n",
        activation,
        include_str!("python/rollout.py").replace("\r\n", "\n")
    );
    let manifest = output.with_extension("activation.json");
    let data = format!(
        "{}\n",
        json!({"plan":plan,"patch":patch,"shadow_patch":shadow_patch,"rollout_patch":rollout_patch,"database":database,"timing":item["timing"]})
    );
    fs::write(&manifest, &data).map_err(|e| e.to_string())?;
    Ok(json!({"manifest":manifest,"id":hash(data)}))
}

fn database(doc: &Value, action: &str) -> Result<Value, String> {
    let path = text(doc, "database")?;
    let output = crate::python()
        .args([
            "-S",
            "-c",
            concat!(
                include_str!("python/rollout.py"),
                "\nimport sys,json\nprint(json.dumps(_px_rollout(sys.argv[1], action=sys.argv[2])))"
            ),
            path,
            action,
        ])
        .output()
        .map_err(|e| e.to_string())?;
    if !output.status.success() {
        return Err(String::from_utf8_lossy(&output.stderr).trim().to_string());
    }
    serde_json::from_slice(&output.stdout).map_err(|e| e.to_string())
}

#[derive(Clone, Copy, PartialEq)]
pub enum Mode {
    Direct,
    Shadow,
    Rollout,
    Rollback,
    Status,
}

pub fn change(manifest: &Path, id: &str, mode: Mode) -> Result<Value, String> {
    let rollback = mode == Mode::Rollback;
    let raw = read(manifest)?;
    if hash(&raw) != id {
        return Err("Approval does not match this manifest".into());
    }
    let doc: Value = serde_json::from_slice(&raw).map_err(|e| e.to_string())?;
    if mode == Mode::Status {
        return database(&doc, "status");
    }
    let plan = &doc["plan"];

    let path = Path::new(plan["caller"][0].as_str().ok_or("Missing caller")?);
    if crate::canonicalize(path).map_err(|e| e.to_string())? != path
        || path.extension().is_none_or(|e| e != "py")
    {
        return Err("Invalid caller path".into());
    }
    let before = String::from_utf8(read(path)?).map_err(|e| e.to_string())?;
    let key = match mode {
        Mode::Rollback => {
            let matches: Vec<_> = ["patch", "shadow_patch", "rollout_patch"]
                .into_iter()
                .filter(|k| {
                    doc[*k]
                        .as_str()
                        .is_some_and(|p| !p.is_empty() && before.contains(p))
                })
                .collect();
            if matches.len() != 1 {
                return Err("Activation absent, ambiguous or modified".into());
            }
            matches[0]
        }
        Mode::Rollout => "rollout_patch",
        Mode::Shadow => "shadow_patch",
        _ => "patch",
    };
    let patch = text(&doc, key)?;
    let rollout = key == "rollout_patch";
    let after = if rollback {
        if patch.is_empty() || before.matches(patch).count() != 1 {
            return Err("Activation absent or modified. No changes made".into());
        }
        before.replacen(patch, "", 1)
    } else {
        if doc["timing"]["accepted"] != true {
            return Err("No repeatable batch speedup".into());
        }
        for key in ["caller", "kernel", "wrapper", "library"] {
            let file = Path::new(plan[key][0].as_str().ok_or("Invalid file")?);
            if artifact(file)? != plan[key] {
                return Err(format!("Stale {key}. Rebuild and review"));
            }
        }
        if hash(&before) != plan["caller"][1] || before.contains("# pyxiom: begin activation") {
            return Err("Caller changed or already active".into());
        }
        format!("{before}{patch}")
    };
    if read(path)? != before.as_bytes() {
        return Err("Concurrent caller edit".into());
    }
    let mut warning = Value::Null;
    if rollout {
        if rollback {
            if let Err(e) = database(&doc, "stop") {
                warning = json!(e);
            }
        } else {
            database(&doc, "init")?;
        }
        if read(path)? != before.as_bytes() {
            return Err("Concurrent caller edit".into());
        }
    }
    replace(path, &after)?;
    Ok(
        json!({"status":if rollback{"ROLLED_BACK"}else{"ACTIVATED"},"file":path,
              "function":plan["function"],"revision":hash(after),"id":id,"restart_required":true,"shadow":key=="shadow_patch","rollout":rollout,"warning":warning}),
    )
}
