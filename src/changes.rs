//! Discover Python files in the working tree. No shell or user-supplied Git options.
use std::{collections::BTreeSet, path::Path, process::Command};

fn git(root: &Path, args: &[&str]) -> Result<Vec<u8>, String> {
    let output = Command::new("git")
        .current_dir(root)
        .env("GIT_OPTIONAL_LOCKS", "0")
        .env("GIT_NO_REPLACE_OBJECTS", "1")
        .env_remove("GIT_DIR")
        .env_remove("GIT_WORK_TREE")
        .env_remove("GIT_INDEX_FILE")
        .args(["-c", "core.fsmonitor=false"])
        .args(args)
        .output()
        .map_err(|e| e.to_string())?;
    if !output.status.success() {
        return Err(String::from_utf8_lossy(&output.stderr).trim().to_owned());
    }
    Ok(output.stdout)
}

fn names(data: Vec<u8>) -> Result<BTreeSet<String>, String> {
    String::from_utf8(data)
        .map_err(|_| "Expected UTF-8 Git paths".to_owned())
        .map(|s| {
            s.split_terminator('\0')
                .filter(|p| p.ends_with(".py"))
                .map(str::to_owned)
                .collect()
        })
}

pub fn changed(root: &Path, base: &str) -> Result<Vec<String>, String> {
    // Porcelain paths are relative to the repository root, even from a subdirectory.
    // --no-renames keeps deletions visible and guarantees one path per record.
    if base == "HEAD" {
        let prefix = if root.join(".git").exists() {
            String::new()
        } else {
            let bytes = git(root, &["rev-parse", "--show-prefix"])
                .map_err(|_| "No Git worktree. Specify files or directory.")?;
            String::from_utf8(bytes)
                .map_err(|_| "Expected UTF-8 Git prefix")?
                .trim_end_matches('\n')
                .to_owned()
        };
        let output = git(
            root,
            &[
                "status",
                "--porcelain=v1",
                "--no-renames",
                "--untracked-files=all",
                "-z",
                "--",
                ".",
            ],
        )?;
        let mut files = Vec::new();
        for record in output.split(|b| *b == 0).filter(|s| !s.is_empty()) {
            let path = record.get(3..).ok_or("Malformed Git status")?;
            if path.ends_with(b".py") {
                let text = std::str::from_utf8(path).map_err(|_| "Expected UTF-8 Git path")?;
                files.push(
                    text.strip_prefix(&prefix)
                        .ok_or("Git path outside workspace")?
                        .to_owned(),
                );
            }
        }
        return Ok(files);
    }
    let mut files = names(git(
        root,
        &[
            "ls-files",
            "--others",
            "--exclude-standard",
            "-z",
            "--",
            ".",
        ],
    )?)?;
    let rev = format!("{base}^{{commit}}");
    let tracked = match git(root, &["rev-parse", "--verify", "--end-of-options", &rev]) {
        Ok(id) => {
            let id = String::from_utf8(id).map_err(|_| "Invalid Git revision")?;
            // Keep deletions visible, including the old path of a rename.
            git(
                root,
                &[
                    "diff",
                    "--no-ext-diff",
                    "--no-textconv",
                    "--name-only",
                    "--no-renames",
                    "--relative",
                    "-z",
                    id.trim(),
                    "--",
                    ".",
                ],
            )?
        }
        Err(_) => return Err("Cannot resolve Git base".into()),
    };
    files.extend(names(tracked)?);
    Ok(files.into_iter().collect())
}

pub fn directory(root: &Path, dir: &str) -> Result<Vec<String>, String> {
    let path = root.join(dir).canonicalize().map_err(|e| e.to_string())?;
    if !path.starts_with(root) || !path.is_dir() {
        return Err("Expected directory inside project root".into());
    }
    let mut paths = vec![];
    crate::collect(&path, &mut paths).map_err(|e| e.to_string())?;
    paths
        .into_iter()
        .map(|path| {
            path.strip_prefix(root)
                .ok()
                .and_then(Path::to_str)
                .map(|s| s.replace(std::path::MAIN_SEPARATOR, "/"))
                .ok_or_else(|| "Expected UTF-8 project path".into())
        })
        .collect()
}

pub fn commit(root: &Path, base: &str) -> Result<String, String> {
    if base.is_empty() || base.starts_with('-') || base.contains(['\n', '\r', '\0']) {
        return Err("Invalid revision".into());
    }
    let data = git(
        root,
        &[
            "rev-parse",
            "--verify",
            "--end-of-options",
            &format!("{base}^{{commit}}"),
        ],
    )?;
    let sha = std::str::from_utf8(&data)
        .map_err(|_| "Invalid commit")?
        .trim();
    if !matches!(sha.len(), 40 | 64) || !sha.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err("Invalid commit".into());
    }
    Ok(sha.to_owned())
}

pub fn compare_file(
    root: &Path,
    sha: &str,
    file: &str,
    function: Option<&str>,
    timeout: u32,
) -> Result<serde_json::Value, String> {
    ComparisonCache::default()
        .compare(root, sha, file, function, timeout, true)
        .map(|(report, _)| report)
}

#[derive(PartialEq)]
struct Key {
    root: std::path::PathBuf,
    base: String,
    file: String,
    revision: String,
    function: Option<String>,
    timeout: u32,
}

#[derive(Default)]
pub struct ComparisonCache(std::collections::VecDeque<(Key, serde_json::Value)>);

impl ComparisonCache {
    pub fn compare(
        &mut self,
        root: &Path,
        sha: &str,
        file: &str,
        function: Option<&str>,
        timeout: u32,
        full_check: bool,
    ) -> Result<(serde_json::Value, Option<String>), String> {
        use serde_json::json;
        use sha2::{Digest, Sha256};
        use std::{fs, path::Component};
        let path = Path::new(file);
        if !path
            .components()
            .all(|c| matches!(c, Component::Normal(_) | Component::CurDir))
            || path.extension().is_none_or(|ext| ext != "py")
        {
            return Err("Expected relative .py path".into());
        }
        let mut full = root.to_owned();
        for part in path.components() {
            full.push(part);
            if full.is_symlink() {
                return Err("Symlink in comparison path".into());
            }
        }
        // Re-resolve symbolic Git refs before every lookup. Only a pinned commit
        // and an identical worktree snapshot can bypass blob reads and Z3.
        let snapshot = if full.try_exists().map_err(|e| e.to_string())? {
            if !full.is_file() {
                return Err("Expected regular file".into());
            }
            Some(fs::read_to_string(&full).map_err(|e| e.to_string())?)
        } else {
            None
        };
        let key = Key {
            root: root.into(),
            base: sha.into(),
            file: file.into(),
            function: function.map(str::to_owned),
            timeout,
            revision: snapshot
                .as_ref()
                .map(|data| format!("{:x}", Sha256::digest(data)))
                .unwrap_or_default(),
        };
        if let Some(idx) = self.0.iter().position(|(k, _)| k == &key) {
            let entry = self.0.remove(idx).unwrap();
            if !full_check {
                let mut value = entry.1.clone();
                self.0.push_back(entry);
                value["cache_hit"] = json!(true);
                return Ok((value, snapshot));
            }
        }
        let entry = git(
            root,
            &["--literal-pathspecs", "ls-tree", "-z", sha, "--", file],
        )?;
        if entry.is_empty() {
            snapshot
                .as_ref()
                .ok_or("File missing from both revisions")?;
            return Ok((
                json!({"schema_version":1,"file":file,"status":"REVIEW_REQUIRED","reason":"FILE_ADDED","base":sha,"revision":key.revision}),
                snapshot,
            ));
        }
        if !entry.starts_with(b"100644 blob ") && !entry.starts_with(b"100755 blob ") {
            return Err("Expected Git blob".into());
        }
        let Some(new) = snapshot else {
            return Ok((
                json!({"schema_version":1,"file":file,"status":"BLOCKED","reason":"FILE_REMOVED","base":sha}),
                None,
            ));
        };
        let oid = std::str::from_utf8(entry.split(|b| *b == b'\t').next().unwrap())
            .map_err(|_| "Invalid tree entry")?
            .split_whitespace()
            .nth(2)
            .ok_or("Missing blob")?;
        let old = String::from_utf8(git(root, &["cat-file", "blob", oid])?)
            .map_err(|_| "Expected UTF-8 baseline")?;
        let mut result = pyxiom::solver::compare::compare(
            &old,
            &new,
            function,
            std::time::Duration::from_millis(timeout.into()),
        );
        result["schema_version"] = json!(1);
        result["file"] = json!(file);
        result["base"] = json!(sha);
        result["revision"] = json!(key.revision);
        result["cache_hit"] = json!(false);
        if matches!(result["status"].as_str(), Some("EQUIVALENT" | "CHANGED")) {
            if self.0.len() >= 128 {
                self.0.pop_front();
            }
            self.0.push_back((key, result.clone()));
        }
        Ok((result, Some(new)))
    }
}
