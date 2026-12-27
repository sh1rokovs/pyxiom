use crate::{frontend, solver};
use serde_json::{Value, json};
use std::time::{Duration, Instant};

pub fn audit(source: &str, name: &str, budget: Duration, detail: bool) -> Value {
    run(source, name, budget, detail, false)
}

pub fn clarify(source: &str, name: &str, budget: Duration, detail: bool) -> Value {
    let mut report = run(source, name, budget, detail, true);
    let mutants = report
        .as_object_mut()
        .unwrap()
        .remove("mutants")
        .unwrap_or(Value::Null);
    let (questions, unique) = crate::questions::generate(source, &mutants, detail);
    report["questions"] = json!(questions);
    report["distinct_inputs"] = json!(unique);
    if detail && !mutants.is_null() {
        report["mutants"] = mutants;
    }
    report
}

fn run(source: &str, name: &str, budget: Duration, detail: bool, clarifying: bool) -> Value {
    let until = Instant::now() + budget;
    let (original, used) =
        match frontend::with_module(source, |module| module.lower(name)).and_then(|r| r) {
            Ok(r) => r,
            Err(frontend::Failure::Invalid(msg)) => {
                return json!({"status":"INVALID_CONTRACT","reason":msg});
            }
            Err(frontend::Failure::Unsupported(msg)) => {
                return json!({"status":"UNSUPPORTED","reason":msg});
            }
        };
    let baseline = solver::prove(&original, until.saturating_duration_since(Instant::now()));
    if baseline["status"] != "PROVED" {
        return json!({"status":"BASELINE_FAILED","baseline":baseline});
    }
    let mut edits = frontend::mutations(source, &used);
    if clarifying {
        // Probe neighbouring thresholds, including rounding constants.
        let mut neighbours = vec![];
        for (range, replacement) in &edits {
            if let Ok(value) = source[range.clone()].parse::<u64>() {
                for next in [value.checked_sub(1), value.checked_add(1)]
                    .into_iter()
                    .flatten()
                {
                    let text = next.to_string();
                    if text != *replacement
                        && !(next == 0 && source[..range.start].trim_end().ends_with("//"))
                    {
                        neighbours.push((range.clone(), text));
                    }
                }
            }
        }
        neighbours.append(&mut edits);
        edits = neighbours;
    }
    let total = edits.len();
    let (mut killed, mut equivalent, mut survived, mut unresolved) = (0, 0, 0, 0);
    let mut results = Vec::new();
    for (range, replacement) in edits {
        if Instant::now() >= until {
            break;
        }
        let mut changed = source.to_owned();
        changed.replace_range(range.clone(), &replacement);
        let mut item = match frontend::parse(&changed, name) {
            Err(_) => json!({"status":"UNSUPPORTED"}),
            Ok(p) => {
                let proof = solver::prove(&p, until.saturating_duration_since(Instant::now()));
                match proof["status"].as_str() {
                    Some("DISPROVED") => {
                        json!({"status":"KILLED","violations":proof["properties"].as_object().unwrap().iter()
                        .filter(|(_,r)|r["status"]=="DISPROVED").map(|(k,_)|k).collect::<Vec<_>>()})
                    }
                    Some("PROVED") => solver::difference(&original, &p, until),
                    _ => proof,
                }
            }
        };
        match item["status"].as_str() {
            Some("KILLED") => killed += 1,
            Some("EQUIVALENT") => equivalent += 1,
            Some("SURVIVED") => survived += 1,
            _ => unresolved += 1,
        }
        if detail || item["status"] == "SURVIVED" {
            item["line"] = json!(source[..range.start].matches('\n').count() + 1);
            item["byte"] = json!(range.start);
            item["from"] = json!(&source[range]);
            item["to"] = json!(replacement);
            results.push(item);
        }
    }
    let skipped = total - killed - equivalent - survived - unresolved;
    let status = if skipped + unresolved > 0 {
        "INCOMPLETE"
    } else if survived > 0 {
        "GAPS"
    } else if killed == 0 {
        "NO_EVIDENCE"
    } else {
        "DETECTED"
    };
    let score = (killed + survived > 0).then(|| killed as f64 / (killed + survived) as f64);
    json!({"status":status,"total":total,"killed":killed,"equivalent":equivalent,"survived":survived,
        "unresolved":unresolved,"skipped":skipped,"score":score,"mutants":results})
}
