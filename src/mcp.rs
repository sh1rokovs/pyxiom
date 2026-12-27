//! Local MCP stdio adapter. A single file snapshot feeds the revision and all checks.
use crate::{failure, server::Server};
use pyxiom::frontend::{self, Module};
use serde::Deserialize;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    fs,
    io::{self, BufRead, Write},
    path::Path,
};

const TOOLS: [(&str, &str); 9] = [
    (
        "compare_behavior",
        "Compare working file to Git base (default HEAD). Check contract drift and return changed outputs for each payment entry.",
    ),
    (
        "generalize_requirements",
        "Preview bounded business rules from recorded payment examples for developer review. Read only.",
    ),
    (
        "prepare_answers",
        "Preview exact postconditions and Python regression tests for explicitly confirmed answers only. Returns source and tests without writing files. Defaults to split_payment.",
    ),
    (
        "clarify_requirements",
        "Find possible missing business rules. Ask up to five concrete payment questions from proven surviving mutants. Neither outcome is authoritative. Run after verification.",
    ),
    (
        "test_contracts",
        "Mutation test one payment function (default split_payment) in memory. Surviving mutants reveal possible specification gaps, not necessarily bugs.",
    ),
    (
        "verify_changes",
        "Verify all changed Python files in one call. Pass file with base for one combined proof and semantic Git comparison. Otherwise choose one of file, files, directory or base. Compact success. Files absent from issues are PROVED on completed batches.",
    ),
    (
        "get_contracts",
        "Read requires and ensures with line numbers, without solving.",
    ),
    (
        "get_proof_obligations",
        "List checks for returns and calls without solving.",
    ),
    (
        "get_counterexamples",
        "Verify current code and return failing properties with input, path and result.",
    ),
];

fn tools() -> Vec<Value> {
    TOOLS.iter().map(|(name,description)|{
        let mut fields=json!({
            "file":{"type":"string","description":"Python file relative to the Pyxiom project root"},
            "function":{"type":"string","description":"Only this function; omit for all payment entries"},
            "revision":{"type":"string","description":"Optional expected file or batch SHA-256"}
        });
        if *name=="compare_behavior" {
            fields["base"]=json!({"type":"string"});
            fields["full"]=json!({"type":"boolean"});
            fields["timeout_ms"]=json!({"type":"integer","minimum":0,"maximum":4294967295u32});
        }
        if matches!(*name,"verify_changes"|"get_counterexamples"){
            fields["full"]=json!({"type":"boolean","description":"Bypass proof cache"});
            fields["timeout_ms"]=json!({"type":"integer","minimum":0,"maximum":4294967295u32});
        }
        if matches!(*name,"test_contracts"|"clarify_requirements"){
            fields["function"]["description"]=json!("Payment entry to mutate, defaults to split_payment");
            fields["timeout_ms"]=json!({"type":"integer","minimum":0,"maximum":4294967295u32});
            fields["detail"]=json!({"type":"boolean"});
        }
        let required=if *name=="prepare_answers"{
            fields["answers"]=json!({"type":"array","minItems":1,"items":{"type":"object","required":["input","answer"],"additionalProperties":false,"properties":{
                "input":{"type":"object","required":["amount","rate"],"additionalProperties":false,"properties":{"amount":{"type":"integer"},"rate":{"type":"integer"}}},
                "answer":{"type":"array","items":{"type":"integer"},"minItems":2,"maxItems":2}
            }}});
            json!(["file","answers"])
        }else if *name=="verify_changes"{
            fields["files"]=json!({"type":"array","items":{"type":"string"},"minItems":1});
            fields["directory"]=json!({"type":"string","description":"Recursively check .py files"});
            fields["base"]=json!({"type":"string","description":"Git revision to compare with working tree"});
            fields["detail"]=json!({"type":"boolean","description":"Return complete reports"});
            json!([])
        }else{json!(["file"])};
        json!({"name":name,"description":description,
            "annotations":{"readOnlyHint":true,"openWorldHint":false},
            "inputSchema":{"type":"object","properties":fields,"required":required,"additionalProperties":false}})
    }).collect()
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Args {
    file: Option<String>,
    files: Option<Vec<String>>,
    directory: Option<String>,
    base: Option<String>,
    function: Option<String>,
    revision: Option<String>,
    timeout_ms: Option<u32>,
    full: Option<bool>,
    detail: Option<bool>,
    answers: Option<Vec<pyxiom::answers::Answer>>,
}

fn inspect(module: &Module, args: &Args, contracts: bool) -> Value {
    let names = args
        .function
        .clone()
        .map(|name| vec![name])
        .unwrap_or_else(|| module.targets());
    if names.is_empty() {
        return json!({"status":"ERROR","reason":"No payment entries"});
    }
    let mut results = json!({});
    for name in names {
        results[&name] = if contracts {
            module
                .contracts(&name)
                .unwrap_or_else(|| json!({"status":"UNSUPPORTED","reason":"No such function"}))
        } else {
            match module.lower(&name) {
                Err(e) => failure(e),
                Ok((p, _)) => {
                    let mut items = vec![];
                    for prop in p.checks.iter().chain(&p.properties) {
                        items.push(json!({"id":prop.name,"kind":prop.kind,"condition":prop.text,"line":prop.site,
                            "contract_line":prop.line,"path":prop.path.steps}));
                    }
                    json!(items)
                }
            }
        }
    }
    json!({"functions":results})
}

fn compact(mut batch: Value, examples: bool) -> Value {
    let Some(reports) = batch["reports"].as_object_mut() else {
        return batch;
    };
    for report in reports.values_mut() {
        let mut summary = json!({"status":report["status"]});
        if let Some(reason) = report.get("reason") {
            summary["reason"] = reason.clone();
        }
        if let Some(props) = report["properties"].as_object() {
            let mut passed = vec![];
            for (name, item) in props {
                if item["status"] == "PROVED" {
                    passed.push(name);
                } else {
                    summary["issues"][name] = item.clone();
                }
            }
            if !examples && !passed.is_empty() {
                summary["proved"] = json!(passed);
            }
        }
        *report = summary;
    }
    if let Some(fields) = batch.as_object_mut() {
        fields.remove("schema_version");
        if fields["removed"] == json!([]) {
            fields.remove("removed");
        }
    }
    batch
}

fn read(root: &Path, file: &str) -> Result<(std::path::PathBuf, String), String> {
    let path = root.join(file).canonicalize().map_err(|e| e.to_string())?;
    let relative = path
        .strip_prefix(root)
        .map_err(|_| "File outside project root")?;
    if !path.is_file() || path.extension().is_none_or(|ext| ext != "py") {
        return Err("Expected a regular .py file".into());
    }
    let raw = fs::read_to_string(&path).map_err(|e| e.to_string())?;
    Ok((relative.to_owned(), raw))
}

fn analyze(
    server: &mut Server,
    path: std::path::PathBuf,
    source: &str,
    name: &str,
    args: &Args,
) -> Value {
    frontend::with_module(&source.replace("\r\n", "\n"), |module| match name {
        "get_contracts" | "get_proof_obligations" => inspect(module, args, name == "get_contracts"),
        _ => server.verify(
            module,
            path,
            args.function.clone(),
            args.timeout_ms,
            args.full.unwrap_or(false),
        ),
    })
    .unwrap_or_else(failure)
}

fn clean(report: &Value) -> bool {
    report["status"] == "PROVED" && report.get("removed").is_none_or(|v| v == &json!([]))
}

fn call(server: &mut Server, root: &Path, name: &str, mut args: Args) -> Result<Value, String> {
    let combined = name == "verify_changes" && args.file.is_some() && args.base.is_some();
    if name == "compare_behavior" || combined {
        if args.directory.is_some() || args.files.is_some() {
            return Err("Expected only file and base".into());
        }
        let sha = crate::changes::commit(root, args.base.as_deref().unwrap_or("HEAD"))?;
        let file = args.file.as_deref().ok_or("Expected file")?;
        let (mut result, snapshot) = server.comparisons.compare(
            root,
            &sha,
            file,
            args.function.as_deref(),
            args.timeout_ms.unwrap_or(5000),
            args.full.unwrap_or(false),
        )?;
        if args
            .revision
            .as_deref()
            .is_some_and(|expected| result["revision"] != expected)
        {
            return Err("Stale revision".into());
        }
        if combined {
            // Git compares previous entries. Prove the current targets independently
            // against the same snapshot, including additions and comparison cache hits.
            let verification = match snapshot {
                Some(raw) => analyze(server, file.into(), &raw, name, &args),
                None => json!({"status":"FILE_REMOVED"}),
            };
            let reports = verification["reports"].as_object();
            let proved = verification["status"] == "PROVED";
            let mut summary = json!({
                "status": if proved {"PROVED"} else {"NOT_PROVED"},
                "checked": reports.map_or(0, |r| r.len())
            });
            if let Some(reports) = reports {
                for (target, report) in reports {
                    if report["status"] != "PROVED" {
                        summary["failures"][target] = report["status"].clone();
                    }
                }
            } else {
                summary["reason"] = verification["status"].clone();
            }
            if args.detail.unwrap_or(false) {
                summary["detail"] = verification;
            }
            result["verification"] = summary;
        }
        return Ok(result);
    }
    let selectors = [
        args.file.is_some(),
        args.files.is_some(),
        args.directory.is_some(),
        args.base.is_some(),
    ];
    if selectors.into_iter().filter(|x| *x).count() > 1 {
        return Err("Choose only one of file, files, directory or base".into());
    }
    if let Some(file) = &args.file {
        let (path, raw) = read(root, file)?;
        let revision = format!("{:x}", Sha256::digest(raw.as_bytes()));
        if args.revision.as_ref().is_some_and(|r| *r != revision) {
            return Err(format!("Stale revision. Current SHA-256 {revision}"));
        }
        if name == "generalize_requirements" {
            return pyxiom::answers::rules::propose(
                &raw,
                args.function.as_deref().unwrap_or("split_payment"),
            );
        }
        if name == "prepare_answers" {
            return pyxiom::answers::prepare(
                &root.join(&path),
                &raw,
                args.function.as_deref().unwrap_or("split_payment"),
                args.answers.as_deref().ok_or("Expected answers")?,
            );
        }
        if matches!(name, "test_contracts" | "clarify_requirements") {
            let analyze = if name == "test_contracts" {
                pyxiom::mutation::audit
            } else {
                pyxiom::mutation::clarify
            };
            let mut audit = analyze(
                &raw,
                args.function.as_deref().unwrap_or("split_payment"),
                std::time::Duration::from_millis(args.timeout_ms.unwrap_or(5000).into()),
                args.detail.unwrap_or(false),
            );
            audit["revision"] = json!(revision);
            return Ok(audit);
        }
        let mut result = analyze(server, path, &raw, name, &args);
        if !args.detail.unwrap_or(false) {
            if name == "verify_changes" && clean(&result) {
                result = json!({"status":"PROVED","checked":result["checked"],"cached":result["cached"]});
            } else if matches!(name, "verify_changes" | "get_counterexamples") {
                result = compact(result, name == "get_counterexamples");
            }
        }
        result["revision"] = json!(revision);
        return Ok(result);
    }
    if name != "verify_changes" {
        return Err("Expected file".into());
    }
    let mut files = if let Some(files) = args.files.take() {
        if files.is_empty() {
            return Err("Empty files list".into());
        }
        files
    } else if let Some(dir) = &args.directory {
        crate::changes::directory(root, dir)?
    } else {
        let mut paths = crate::changes::changed(root, args.base.as_deref().unwrap_or("HEAD"))?;
        paths.retain(|file| {
            let path = root.join(file);
            !path
                .canonicalize()
                .is_ok_and(|p| p.starts_with(root) && pyxiom::answers::is_generated_test(&path))
        });
        paths
    };
    files.sort();
    files.dedup();
    if files.is_empty() {
        if args.revision.is_some() {
            return Err("Stale revision. No files remain".into());
        }
        return Ok(json!({"status":"NO_CHANGES","files":0}));
    }

    // Bind the batch to the same bytes we prove, including the ordered file names.
    let mut digest = Sha256::new();
    let mut snapshots = Vec::new();
    for file in &files {
        digest.update((file.len() as u64).to_be_bytes());
        digest.update(file.as_bytes());
        let snapshot = read(root, file);
        match &snapshot {
            Ok((_, raw)) => {
                digest.update([1]);
                digest.update(Sha256::digest(raw.as_bytes()));
            }
            Err(_) => digest.update([0]),
        }
        snapshots.push(snapshot);
    }
    let revision = format!("{:x}", digest.finalize());
    if args.revision.as_ref().is_some_and(|r| *r != revision) {
        return Err(format!("Stale revision. Current SHA-256 {revision}"));
    }
    let mut issues = json!({});
    let mut reports = json!({});
    let mut cached = 0;
    let mut proved = 0;
    let detail = args.detail.unwrap_or(false);
    for (file, snapshot) in files.iter().zip(snapshots) {
        let report = match snapshot {
            Ok((path, raw)) => {
                let mut result = analyze(server, path, &raw, name, &args);
                if detail {
                    result["revision"] = json!(format!("{:x}", Sha256::digest(raw.as_bytes())));
                }
                result
            }
            Err(reason) => json!({"status":"ERROR","reason":reason}),
        };
        if report["checked"] == json!([])
            && report["cached"].as_array().is_some_and(|a| !a.is_empty())
        {
            cached += 1;
        }
        if clean(&report) {
            proved += 1;
        } else {
            let mut problem = compact(report.clone(), true);
            if problem["status"] == "PROVED" {
                problem["status"] = json!("TARGETS_REMOVED");
            }
            if let Some(fields) = problem.as_object_mut() {
                fields.remove("cached");
                fields.remove("checked");
                if let Some(items) = fields.get_mut("reports").and_then(Value::as_object_mut) {
                    items.retain(|_, v| v["status"] != "PROVED");
                }
            }
            issues[file] = problem;
        }
        if detail {
            reports[file] = report;
        }
    }
    let mut result =
        json!({"status":"PROVED","files":files.len(),"cached":cached,"revision":revision});
    if proved != files.len() {
        result["status"] = json!("FAILED");
        if proved > 0 {
            result["other_files"] = json!("PROVED");
        }
        result["issues"] = issues;
    }
    if detail {
        result["reports"] = reports;
    }
    Ok(result)
}

fn rpc(server: &mut Server, root: &Path, request: Value, ready: &mut bool) -> Option<Value> {
    let id = &request["id"];
    let error = |code: i32, message: &str| json!({"jsonrpc":"2.0","id":id,"error":{"code":code,"message":message}});
    if request["jsonrpc"] != "2.0" || !request["method"].is_string() {
        return Some(error(-32600, "Invalid request"));
    }
    let method = request["method"].as_str()?;
    let params = &request["params"];
    request.get("id")?;
    let response = match method {
        "initialize" => {
            let protocol = params["protocolVersion"]
                .as_str()
                .filter(|v| {
                    matches!(
                        *v,
                        "2024-11-05" | "2025-03-26" | "2025-06-18" | "2025-11-25"
                    )
                })
                .unwrap_or("2025-11-25");
            *ready = true;
            json!({"protocolVersion":protocol,"capabilities":{"tools":{}},
                "serverInfo":{"name":"pyxiom","version":env!("CARGO_PKG_VERSION")}})
        }
        "ping" => json!({}),
        _ if !*ready => return Some(error(-32002, "Initialize first")),
        "tools/list" => json!({"tools":tools()}),
        "tools/call" => {
            let Some(name) = params["name"].as_str() else {
                return Some(error(-32602, "Missing tool name"));
            };
            let Some(tool) = tools().into_iter().find(|t| t["name"] == name) else {
                return Some(error(-32602, "Unknown tool"));
            };
            let empty = json!({});
            let args = params.get("arguments").unwrap_or(&empty);
            if args.as_object().is_none_or(|o| {
                o.keys()
                    .any(|k| tool["inputSchema"]["properties"].get(k).is_none())
            }) {
                return Some(error(-32602, "Invalid arguments"));
            }
            let args = match serde_json::from_value(args.clone()) {
                Ok(a) => a,
                Err(e) => return Some(error(-32602, &e.to_string())),
            };
            let (failed, text) = match call(server, root, name, args) {
                Ok(value) => (value["status"] == "ERROR", value.to_string()),
                Err(reason) => (true, reason),
            };
            json!({"content":[{"type":"text","text":text}],"isError":failed})
        }
        _ => return Some(error(-32601, "Method not found")),
    };
    Some(json!({"jsonrpc":"2.0","id":id,"result":response}))
}

pub fn serve(root: &Path) -> io::Result<()> {
    let root = root.canonicalize()?;
    let mut server = Server::default();
    let mut ready = false;
    let mut out = io::stdout().lock();
    for line in io::stdin().lock().lines() {
        let response = match serde_json::from_str(&line?) {
            Ok(request) => rpc(&mut server, &root, request, &mut ready),
            Err(_) => Some(
                json!({"jsonrpc":"2.0","id":null,"error":{"code":-32700,"message":"Parse error"}}),
            ),
        };
        if let Some(value) = response {
            writeln!(out, "{value}")?;
            out.flush()?;
        }
    }
    Ok(())
}
