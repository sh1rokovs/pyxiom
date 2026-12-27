use pyxiom::{frontend, solver};
use serde_json::json;
use std::{
    fs,
    hint::black_box,
    time::{Duration, Instant},
};

fn measure(name: &str, source: &str, expected: &str) -> serde_json::Value {
    let mut parse_ms = vec![];
    let mut prove_ms = vec![];
    let mut paths = 0;
    for i in 0..34 {
        let start = Instant::now();
        let program = frontend::parse(black_box(source), "split_payment").unwrap_or_else(|err| {
            let (frontend::Failure::Invalid(msg) | frontend::Failure::Unsupported(msg)) = err;
            panic!("{name}: {msg}")
        });
        let parsed = Instant::now();
        let report = solver::prove(&program, Duration::from_secs(5));
        let done = Instant::now();
        assert_eq!(report["status"], expected, "{name}: {report}");
        paths = program
            .properties
            .iter()
            .filter(|p| p.name == "fee")
            .count();
        if i >= 3 {
            parse_ms.push((parsed - start).as_secs_f64() * 1000.);
            prove_ms.push((done - parsed).as_secs_f64() * 1000.);
        }
    }
    let total_ms: Vec<_> = parse_ms.iter().zip(&prove_ms).map(|(a, b)| a + b).collect();
    json!({"paths":paths,"parse_ms":parse_ms,"prove_ms":prove_ms,"total_ms":total_ms})
}

// Each comparison takes another bit of the payment. Both arms preserve the
// amount, so the four original properties and the number of inputs stay fixed.
fn scaling(depth: usize) -> String {
    let mut source = include_str!("../examples/correct.py").to_string();
    let mut branches = String::new();
    for bit in 0..depth {
        let d = 1 << bit;
        branches += &format!(
            "    if amount // {d} == 2 * (amount // {}):\n        amount = amount + 0\n",
            2 * d
        );
    }
    source = source.replace("    platform =", &format!("{branches}    platform ="));
    source
}

fn main() {
    let mut data = json!({});
    for (name, status) in [
        ("correct", "PROVED"),
        ("rounding", "DISPROVED"),
        ("wrong_rate", "DISPROVED"),
        ("branches", "PROVED"),
        ("bad_call", "DISPROVED"),
    ] {
        let source = fs::read_to_string(format!("examples/{name}.py")).unwrap();
        data[name] = measure(name, &source, status);
    }
    for depth in 1..=4 {
        let name = format!("depth_{depth}");
        data[&name] = measure(&name, &scaling(depth), "PROVED");
    }
    println!("{data:#}");
}
