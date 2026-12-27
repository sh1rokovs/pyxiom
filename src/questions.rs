//! Group proven differences by concrete input. A witness is evidence of
//! ambiguity, never a recommendation to choose one particular implementation.
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Default)]
struct Group {
    lines: BTreeSet<u64>,
    alternatives: Vec<Value>,
    edits: Vec<Value>,
    priority: u8,
    topic: &'static str,
}

fn classify(line: &str, from: &str, to: &str) -> (u8, &'static str) {
    if matches!(from, "<" | "<=" | ">" | ">=" | "==" | "!=") {
        return (3, "включается ли граница в условие");
    }
    if matches!(from, "and" | "or" | "not") {
        return (4, "как сочетать условия");
    }
    if let (Ok(a), Ok(b)) = (from.parse::<u64>(), to.parse::<u64>())
        && a.abs_diff(b) == 1
        && a > 2
    {
        return (5, "какое значение тарифа или порога применять");
    }
    if line.contains("//") {
        return (2, "как считать и округлять комиссию");
    }
    (1, "как рассчитывать комиссию")
}

pub(crate) fn generate(source: &str, mutants: &Value, detail: bool) -> (Vec<Value>, usize) {
    let lines: Vec<_> = source.lines().collect();
    let mut groups = BTreeMap::<String, Group>::new();
    for m in mutants
        .as_array()
        .into_iter()
        .flatten()
        .filter(|m| m["status"] == "SURVIVED")
    {
        let g = groups.entry(m["input"].to_string()).or_default();
        let line = m["line"].as_u64().unwrap();
        let (priority, topic) = classify(
            lines[line as usize - 1],
            m["from"].as_str().unwrap(),
            m["to"].as_str().unwrap(),
        );
        if priority > g.priority {
            g.priority = priority;
            g.topic = topic;
        }
        g.lines.insert(line);
        if !g.alternatives.contains(&m["mutant"]) {
            g.alternatives.push(m["mutant"].clone());
        }
        g.edits.push(m.clone());
    }
    let mut ranked: Vec<_> = groups.into_values().collect();
    let count = ranked.len();
    let mut seen = BTreeSet::new();
    let mut result = vec![];
    // Prefer previously uncovered locations, then near-boundary edits.
    while !ranked.is_empty() && result.len() < 5 {
        let i = ranked
            .iter()
            .enumerate()
            .max_by_key(|(_, g)| {
                (
                    !g.lines.is_subset(&seen),
                    g.priority,
                    g.lines.len(),
                    g.edits.len(),
                )
            })
            .unwrap()
            .0;
        let g = ranked.remove(i);
        seen.extend(&g.lines);
        let first = &g.edits[0];
        let input = &first["input"];
        let options = std::iter::once(&first["original"])
            .chain(&g.alternatives)
            .map(|pair| format!("({}, {})", pair[0], pair[1]))
            .collect::<Vec<_>>()
            .join(", ");
        let text = format!(
            "При сумме {} и ставке {} {}? Контракт допускает пары (выплата, комиссия) {}. Какой из этих вариантов верен или нужен другой результат?",
            input["amount"], input["rate"], g.topic, options
        );
        let mut q = json!({"question":text,"input":input,"original":first["original"],
            "alternatives":g.alternatives,"lines":g.lines,"support":g.edits.len()});
        if detail {
            q["bytes"] = json!(g.edits.iter().map(|m| &m["byte"]).collect::<Vec<_>>());
        }
        result.push(q);
    }
    (result, count)
}
