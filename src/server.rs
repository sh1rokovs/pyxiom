use super::{decorate, evaluate, failure, locate};
use pyxiom::frontend::{self, Module};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, VecDeque},
    fs,
    io::{self, BufRead, Write},
    path::{Path, PathBuf},
};

#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
enum Method {
    Prove,
    VerifyChanges,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    method: Method,
    file: PathBuf,
    function: Option<String>,
    functions: Option<Vec<String>>,
    timeout_ms: Option<u32>,
    #[serde(default)]
    full: bool,
}

// In-memory only: engine, loaded Z3, and the exact_builtin_int model are
// immutable for the lifetime of this cache. Never persist entries across runs.
struct Entry {
    file: PathBuf,
    name: String,
    timeout: u32,
    definitions: BTreeMap<String, (String, usize)>,
    report: Value,
    property_keys: Vec<String>,
}

impl Entry {
    fn reuse(&mut self, module: &Module, timeout: u32) -> Option<Value> {
        if self.timeout != timeout {
            return None;
        }
        let mut moved = false;
        for (name, (body, line)) in &self.definitions {
            let (current, start) = module.definition(name)?;
            if body != current {
                return None;
            }
            moved |= *line != start;
        }
        if moved {
            // Call-site keys contain line numbers. Reformat only complete proofs
            // of identical definitions. Counterexample traces require a fresh run.
            if self.report["status"] != "PROVED" {
                return None;
            }
            let (p, used) = module.lower(&self.name).ok()?;
            if !used.iter().eq(self.definitions.keys())
                || self.property_keys.len() != p.checks.len() + p.properties.len()
            {
                return None;
            }
            let mut properties = json!({});
            let mut keys = Vec::new();
            for (prop, key) in p
                .checks
                .iter()
                .chain(&p.properties)
                .zip(&self.property_keys)
            {
                let mut item = self.report["properties"].get(key)?.clone();
                if item["status"] != "PROVED" {
                    return None;
                }
                item["contract_line"] = json!(prop.line);
                properties[&prop.name] = item;
                keys.push(prop.name.clone());
            }
            self.property_keys = keys;
            self.report["properties"] = properties;
            self.report = locate(self.report.take(), &p, &self.file, &self.name);
            for (name, (_, line)) in &mut self.definitions {
                *line = module.definition(name)?.1;
            }
        }
        let mut result = self.report.clone();
        result["cache_hit"] = json!(true);
        Some(result)
    }
}

const CAPACITY: usize = 256;

#[derive(Default)]
pub(crate) struct Server {
    pub(crate) comparisons: crate::changes::ComparisonCache,
    previous_targets: VecDeque<(PathBuf, Vec<String>)>,
    entries: VecDeque<Entry>,
}

fn error(reason: impl ToString) -> Value {
    json!({"status":"ERROR","reason":reason.to_string()})
}

impl Server {
    fn prove(
        &mut self,
        module: &Module,
        file: &Path,
        name: &str,
        timeout: u32,
        full: bool,
    ) -> Value {
        let old = self
            .entries
            .iter()
            .position(|e| e.file == file && e.name == name)
            .and_then(|i| self.entries.remove(i));
        if !full
            && let Some(mut entry) = old
            && let Some(report) = entry.reuse(module, timeout)
        {
            self.entries.push_back(entry);
            return report;
        }
        let (program, used) = match module.lower(name) {
            Ok(result) => result,
            Err(e) => return decorate(failure(e), file, name),
        };
        let mut report = decorate(evaluate(&program, file, name, timeout, false), file, name);
        report["cache_hit"] = json!(false);
        report["dependencies"] = json!(
            used.iter()
                .filter(|s| s.as_str() != name)
                .collect::<Vec<_>>()
        );
        if matches!(report["status"].as_str(), Some("PROVED" | "DISPROVED"))
            && report["properties"].as_object().is_some_and(|items| {
                items
                    .values()
                    .all(|p| matches!(p["status"].as_str(), Some("PROVED" | "DISPROVED")))
            })
        {
            let definitions = used
                .into_iter()
                .map(|n| {
                    let (body, line) = module.definition(&n).expect("lowered function");
                    (n, (body.to_owned(), line))
                })
                .collect();
            if self.entries.len() == CAPACITY {
                self.entries.pop_front();
            }
            self.entries.push_back(Entry {
                file: file.to_owned(),
                name: name.into(),
                timeout,
                definitions,
                report: report.clone(),
                property_keys: program
                    .checks
                    .iter()
                    .chain(&program.properties)
                    .map(|p| p.name.clone())
                    .collect(),
            });
        }
        report
    }

    fn request(&mut self, req: Request) -> Value {
        let source = match fs::read_to_string(&req.file) {
            Ok(s) => s.replace("\r\n", "\n"),
            Err(e) => return error(e),
        };
        frontend::with_module(&source, |module| self.batch(module, req)).unwrap_or_else(failure)
    }

    pub(crate) fn verify(
        &mut self,
        module: &Module,
        file: PathBuf,
        function: Option<String>,
        timeout_ms: Option<u32>,
        full: bool,
    ) -> Value {
        self.batch(
            module,
            Request {
                method: Method::VerifyChanges,
                file,
                function: None,
                functions: function.map(|f| vec![f]),
                timeout_ms,
                full,
            },
        )
    }

    fn batch(&mut self, module: &Module, req: Request) -> Value {
        let timeout = req.timeout_ms.unwrap_or(5000);
        let automatic = req.functions.is_none();
        let mut targets = match req.method {
            Method::Prove if req.functions.is_none() => {
                let name = req.function.as_deref().unwrap_or("split_payment");
                return self.prove(module, &req.file, name, timeout, req.full);
            }
            Method::VerifyChanges if req.function.is_none() => {
                req.functions.unwrap_or_else(|| module.targets())
            }
            _ => return error("Use function with prove or functions with verify_changes"),
        };
        targets.sort();
        targets.dedup();
        let mut removed = Vec::new();
        if automatic {
            if let Some(i) = self
                .previous_targets
                .iter()
                .position(|(path, _)| path == &req.file)
                && let Some((_, previous)) = self.previous_targets.remove(i)
            {
                removed = previous
                    .into_iter()
                    .filter(|t| targets.binary_search(t).is_err())
                    .collect();
            }
            if self.previous_targets.len() == CAPACITY {
                self.previous_targets.pop_front();
            }
            self.previous_targets
                .push_back((req.file.clone(), targets.clone()));
        }
        if targets.is_empty() {
            let mut report = error("No verification targets");
            report["removed"] = json!(removed);
            return report;
        }
        let mut reports = json!({});
        let mut cached = vec![];
        let mut checked = vec![];
        for name in &targets {
            let report = self.prove(module, &req.file, name, timeout, req.full);
            if report["cache_hit"] == true {
                cached.push(name);
            } else {
                checked.push(name);
            }
            reports[name] = report;
        }
        let status = [
            "ERROR",
            "DISPROVED",
            "INVALID_CONTRACT",
            "UNSUPPORTED",
            "TIMEOUT",
            "UNKNOWN",
            "PROVED",
        ]
        .into_iter()
        .find(|s| targets.iter().any(|name| reports[name]["status"] == *s))
        .unwrap_or("ERROR");
        json!({"schema_version":1,"status":status,"checked":checked,"cached":cached,"removed":removed,"reports":reports})
    }
}

pub fn serve() -> io::Result<()> {
    let mut server = Server::default();
    let mut out = io::stdout().lock();
    for line in io::stdin().lock().lines() {
        let line = line?;
        let response = match serde_json::from_str(&line) {
            Ok(req) => server.request(req),
            Err(e) => error(e),
        };
        writeln!(out, "{response}")?;
        out.flush()?;
    }
    Ok(())
}
