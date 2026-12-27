use crate::ir::*;
use num_bigint::BigInt;
use serde_json::{Value, json};
use std::time::{Duration, Instant};
use z3::{
    Params, SatResult, Solver,
    ast::{Ast, Bool, Int},
};

fn symbolic(program: &Program) -> Vec<Int> {
    symbolic_with(
        &program.ops,
        vec![Int::new_const("amount"), Int::new_const("rate")],
    )
}

fn symbolic_with(ops: &[Op], mut v: Vec<Int>) -> Vec<Int> {
    for op in ops {
        v.push(match *op {
            Op::Const(ref n) => n.to_string().parse().expect("valid integer"),
            Op::Add(a, b) => &v[a] + &v[b],
            Op::Sub(a, b) => &v[a] - &v[b],
            Op::Mul(a, b) => &v[a] * &v[b],
            Op::Div(a, b) => v[a].div(&v[b]),
            Op::Select(ref test, a, b) => formula(test, &v).ite(&v[a], &v[b]).simplify(),
        });
    }
    v
}

fn formula(tests: &Condition, v: &[Int]) -> Bool {
    match tests {
        Condition::All(cs) => Bool::and(&cs.iter().map(|c| formula(c, v)).collect::<Vec<_>>()),
        Condition::Any(cs) => Bool::or(&cs.iter().map(|c| formula(c, v)).collect::<Vec<_>>()),
        Condition::Not(c) => formula(c, v).not(),
        &Condition::Compare(a, r, b) => match r {
            Rel::Eq => v[a].eq(&v[b]),
            Rel::Ne => v[a].ne(&v[b]),
            Rel::Lt => v[a].lt(&v[b]),
            Rel::Le => v[a].le(&v[b]),
            Rel::Gt => v[a].gt(&v[b]),
            Rel::Ge => v[a].ge(&v[b]),
        },
    }
}

enum Answer {
    Sat([BigInt; 2]),
    Unsat,
    Unknown(String),
    Timeout(String),
    Error(String),
}

fn numeral(n: Int) -> Option<BigInt> {
    let s = n.to_string();
    if let Some(abs) = s.strip_prefix("(- ").and_then(|x| x.strip_suffix(')')) {
        return Some(-abs.parse::<BigInt>().ok()?);
    }
    s.parse().ok()
}

// Read the model before leaving the scope, including on timeout or error.
fn query(solver: &Solver, goal: &Bool, v: &[Int], until: Instant) -> Answer {
    solver.push();
    solver.assert(goal);
    let answer = solve(solver, v, until);
    match solver.pop(1) {
        Ok(()) => answer,
        Err(e) => Answer::Error(e.to_string()),
    }
}

fn solve(solver: &Solver, v: &[Int], until: Instant) -> Answer {
    let ms = until.saturating_duration_since(Instant::now()).as_millis();
    if ms == 0 {
        return Answer::Timeout("Solver budget exhausted".into());
    }
    let mut params = Params::new();
    params.set_u32("timeout", ms.min(u32::MAX as u128) as u32);
    if let Err(error) = solver.set_params(&params) {
        return Answer::Error(error.to_string());
    }
    match solver.check() {
        SatResult::Unsat => Answer::Unsat,
        SatResult::Sat => {
            let Some(model) = solver.get_model() else {
                return Answer::Unknown("Missing model".into());
            };
            let read = |x| model.eval(x, true).and_then(numeral);
            match (read(&v[0]), read(&v[1])) {
                (Some(a), Some(r)) => Answer::Sat([a, r]),
                _ => Answer::Unknown("Non-integer model".into()),
            }
        }
        SatResult::Unknown => {
            let reason = solver
                .get_reason_unknown()
                .unwrap_or_else(|| "unknown".into());
            if reason.contains("timeout") {
                Answer::Timeout(reason)
            } else {
                Answer::Unknown(reason)
            }
        }
    }
}

// Check the complement too: a changed contract may allow rates outside 0..=100.
fn split_rates(goal: &Bool, v: &[Int], until: Instant) -> Answer {
    // Each specialization substitutes rate in the entire formula, including requires.
    let solver = Solver::new();
    let rate = &v[1];
    let outside = Bool::or(&[rate.lt(0), rate.gt(100)]);
    match query(&solver, &Bool::and(&[goal, &outside]), v, until) {
        Answer::Unsat => (),
        other => return other,
    }
    for r in 0..=100 {
        let fixed = goal.substitute(&[(rate, &Int::from_i64(r))]);
        match query(&solver, &fixed, v, until) {
            Answer::Unsat => (),
            Answer::Sat([amount, _]) => return Answer::Sat([amount, r.into()]),
            other => return other,
        }
    }
    Answer::Unsat
}

fn number(n: &BigInt) -> Value {
    serde_json::from_str(&n.to_string()).expect("valid JSON integer")
}

fn diagnostic(answer: Answer) -> Value {
    let (status, reason) = match answer {
        Answer::Timeout(s) => ("TIMEOUT", s),
        Answer::Unknown(s) => ("UNKNOWN", s),
        Answer::Error(s) => ("ERROR", s),
        _ => unreachable!(),
    };
    json!({"status":status,"reason":reason})
}

fn witness(p: &Program, paths: &[&Property], input: [BigInt; 2]) -> Value {
    let v = p.replay(input);
    let args = json!({"amount":number(&v[0]),"rate":number(&v[1])});
    let Some(prop) = paths.iter().find(|prop| {
        holds(&p.pre, &v)
            && !holds(&prop.condition, &v)
            && prop
                .path
                .guards
                .iter()
                .all(|(cond, taken)| holds(cond, &v) == *taken)
    }) else {
        return json!({"status":"UNKNOWN","reason":"Counterexample replay failed","input":args});
    };
    let mut report = json!({"status":"DISPROVED","input":args,"path":prop.path.steps,
        "line":prop.site,"function":prop.function,"kind":prop.kind,"condition":prop.text});
    for (step, test) in &prop.path.joins {
        report["path"][*step]["taken"] = json!(holds(test, &v));
    }
    for (key, id) in &prop.arguments {
        report["arguments"][key] = number(&v[*id]);
    }
    match prop.outputs.as_slice() {
        [a, b] => report["result"] = json!([number(&v[*a]), number(&v[*b])]),
        [a] => report["result"] = number(&v[*a]),
        _ => (),
    }
    if let Condition::Compare(sum, Rel::Eq, 0) = &prop.condition
        && let Some(Op::Add(x, y)) = sum.checked_sub(2).and_then(|i| p.ops.get(i))
        && [*x, *y] == prop.outputs.as_slice()
    {
        report["expected_total"] = number(&v[0]);
        report["actual_total"] = number(&v[*sum]);
    }
    report
}

fn violation(prop: &Property, v: &[Int]) -> Bool {
    let mut terms = vec![];
    for (cond, taken) in &prop.path.guards {
        let guard = formula(cond, v);
        terms.push(if *taken { guard } else { guard.not() });
    }
    terms.push(formula(&prop.condition, v).not());
    Bool::and(&terms)
}

fn direct_deadline(now: Instant, until: Instant) -> Instant {
    // A mutation batch shares one deadline. A hard nonlinear query should
    // switch to exact rate splitting before it consumes the rest of the batch.
    let remaining = until.saturating_duration_since(now);
    now + (remaining / 2).min(Duration::from_millis(250))
}

fn check(
    solver: &Solver,
    p: &Program,
    paths: &[&Property],
    v: &[Int],
    pre: &Bool,
    until: Instant,
) -> Value {
    // A property fails if any reachable return violates it.
    let violations: Vec<_> = paths.iter().map(|prop| violation(prop, v)).collect();
    let goal = Bool::or(&violations).simplify();
    let first = direct_deadline(Instant::now(), until);
    let answer = match query(solver, &goal, v, first) {
        Answer::Timeout(_) | Answer::Unknown(_) if Instant::now() < until => {
            split_rates(&Bool::and(&[pre, &goal]), v, until)
        }
        answer => answer,
    };
    let mut entry = match answer {
        Answer::Unsat => json!({"status":"PROVED"}),
        Answer::Sat(input) => witness(p, paths, input),
        other => diagnostic(other),
    };
    entry["contract_line"] = json!(paths[0].line);
    entry
}

fn rank(entry: &Value) -> usize {
    ["ERROR", "DISPROVED", "TIMEOUT", "UNKNOWN", "PROVED"]
        .iter()
        .position(|s| entry["status"] == *s)
        .unwrap()
}

pub fn prove(p: &Program, budget: Duration) -> Value {
    let until = Instant::now() + budget;
    obligations(p, &symbolic(p), until, true)
}

fn obligations(p: &Program, v: &[Int], until: Instant, postconditions: bool) -> Value {
    let pre = formula(&p.pre, v);
    let solver = Solver::new();
    solver.assert(&pre);
    match solve(&solver, v, until) {
        Answer::Unsat => {
            return json!({"status":"INVALID_CONTRACT","reason":"Inconsistent requires"});
        }
        Answer::Sat(_) => (),
        other => return diagnostic(other),
    }
    let mut props = serde_json::Map::new();
    // No caller guarantee is reported until all reachable calls and returns are valid.
    for prop in &p.checks {
        let entry = check(&solver, p, &[prop], v, &pre, until);
        let ok = entry["status"] == "PROVED";
        props.insert(prop.name.clone(), entry);
        if !ok {
            return json!({"status":props[&prop.name]["status"],"properties":props,
                "failure_line":prop.site,"reason":format!("{}: {} at line {}",prop.function,prop.text,prop.site)});
        }
    }
    if !postconditions {
        return json!({"status":"PROVED"});
    }
    if p.properties.is_empty() {
        return json!({"status":"INVALID_CONTRACT","reason":"Missing ensures"});
    }
    let mut groups = std::collections::BTreeMap::new();
    for prop in &p.properties {
        groups.entry(&prop.name).or_insert_with(Vec::new).push(prop);
    }
    for (name, paths) in groups {
        props.insert(name.clone(), check(&solver, p, &paths, v, &pre, until));
    }
    let worst = props.values().min_by_key(|e| rank(e)).unwrap();
    json!({"status":worst["status"],"properties":props,"failure_line":worst["line"]})
}
#[cfg(test)]
mod tests {
    use super::*;
    use crate::frontend;

    #[test]
    fn direct_probe_reserves_time_for_fallback_and_later_mutants() {
        let now = Instant::now();
        let budget = |ms| direct_deadline(now, now + Duration::from_millis(ms)) - now;
        assert_eq!(budget(0), Duration::ZERO);
        assert_eq!(budget(100), Duration::from_millis(50));
        assert!(budget(60_000) <= Duration::from_millis(250));
    }

    #[test]
    fn scoped_queries_preserve_preconditions_and_pop_on_timeout() {
        let solver = Solver::new();
        let v = [Int::new_const("amount"), Int::new_const("rate")];
        solver.assert(v[0].gt(0));
        let deadline = Instant::now() + Duration::from_secs(5);
        assert!(matches!(
            query(&solver, &v[0].eq(0), &v, deadline),
            Answer::Unsat
        ));
        assert!(matches!(
            query(&solver, &v[0].eq(1), &v, Instant::now()),
            Answer::Timeout(_)
        ));
        for n in [2, 3] {
            assert!(matches!(
                query(&solver, &v[0].eq(n), &v, deadline),
                Answer::Sat(_)
            ));
        }
        assert!(matches!(
            query(&solver, &v[0].eq(0), &v, deadline),
            Answer::Unsat
        ));
    }

    #[test]
    fn sequential_assignments_do_not_expand_paths() {
        let p = frontend::parse(include_str!("../benches/tiered.py"), "split_payment").unwrap();
        assert_eq!(p.properties.len(), 4);
        assert_eq!(p.properties[0].path.joins.len(), 4);
        assert!(p.properties[0].path.guards.is_empty());
    }

    #[test]
    fn fallback_checks_last_rate_and_unbounded_amount() {
        let v = [Int::new_const("amount"), Int::new_const("rate")];
        let goal = Bool::and(&[v[1].eq(100), v[0].gt(1000000)]);
        let deadline = Instant::now() + Duration::from_secs(5);
        let Answer::Sat([a, r]) = split_rates(&goal, &v, deadline) else {
            panic!("missing witness")
        };
        assert!(a > 1000000.into());
        assert_eq!(r, 100.into());
    }

    #[test]
    fn fallback_does_not_assume_rate_bounds() {
        let v = [Int::new_const("amount"), Int::new_const("rate")];
        let deadline = Instant::now() + Duration::from_secs(5);
        assert!(matches!(
            split_rates(&v[1].eq(101), &v, deadline),
            Answer::Sat(_)
        ));
        assert!(matches!(
            split_rates(&v[1].eq(101), &v, Instant::now()),
            Answer::Timeout(_)
        ));
    }

    #[test]
    fn fallback_proves_all_rates() {
        let p = frontend::parse(include_str!("../examples/correct.py"), "split_payment").unwrap();
        let v = symbolic(&p);
        let goal = Bool::and(&[
            formula(&p.pre, &v),
            formula(&p.properties[0].condition, &v).not(),
        ]);
        assert!(matches!(
            split_rates(&goal, &v, Instant::now() + Duration::from_secs(5)),
            Answer::Unsat
        ));
    }

    #[test]
    fn incorrect_witness_never_disproves_property() {
        let p = frontend::parse(include_str!("../examples/correct.py"), "split_payment").unwrap();
        let report = witness(&p, &[&p.properties[0]], [101.into(), 10.into()]);
        assert_eq!(report["status"], "UNKNOWN");
    }
}

#[cfg(test)]
mod flow_tests {
    use super::*;
    use crate::frontend;

    fn analyze(source: &str) -> Value {
        let p = frontend::parse(source, "split_payment").unwrap();
        prove(&p, Duration::from_secs(5))
    }

    #[test]
    fn paths_through_helper_are_proved() {
        let report = analyze(include_str!("../examples/branches.py"));
        assert_eq!(report["status"], "PROVED");
    }

    #[test]
    fn failing_call_blocks_caller() {
        let report = analyze(include_str!("../examples/bad_call.py"));
        assert_eq!(report["status"], "DISPROVED");
        assert!(report["properties"].get("conservation").is_none());
        let failure = &report["properties"]["commission.requires.3@19"];
        assert_eq!(failure["input"]["rate"], 0);
        assert_eq!(failure["path"][0]["taken"], false);
    }

    #[test]
    fn successful_later_path_cannot_hide_failure() {
        let report = analyze(include_str!("../examples/bad_branch.py"));
        assert_eq!(report["status"], "DISPROVED");
        assert_eq!(report["properties"]["conservation"]["line"], 18);
    }
}

/// Compare return pairs under the same inputs, after both versions have
/// discharged all call, reachability and return obligations.
pub(crate) fn difference(original: &Program, mutant: &Program, until: Instant) -> Value {
    difference_with(
        original,
        mutant,
        &symbolic(original),
        &symbolic(mutant),
        until,
    )
}

fn difference_with(
    original: &Program,
    mutant: &Program,
    a: &[Int],
    b: &[Int],
    until: Instant,
) -> Value {
    fn outputs(p: &Program, v: &[Int]) -> [Int; 2] {
        let mut result = [Int::from_i64(0), Int::from_i64(0)];
        for prop in p
            .properties
            .iter()
            .filter(|x| x.name == p.properties[0].name)
        {
            let conditions: Vec<_> = prop
                .path
                .guards
                .iter()
                .map(|(c, taken)| {
                    let guard = formula(c, v);
                    if *taken { guard } else { guard.not() }
                })
                .collect();
            let guard = Bool::and(&conditions);
            for (item, id) in result.iter_mut().zip(&prop.outputs) {
                *item = guard.ite(&v[*id], &*item);
            }
        }
        result
    }
    fn concrete(p: &Program, input: &[BigInt; 2]) -> Option<[Value; 2]> {
        let v = p.replay(input.clone());
        let path = p
            .properties
            .iter()
            .find(|prop| prop.path.guards.iter().all(|(c, b)| holds(c, &v) == *b))?;
        holds(&p.pre, &v).then(|| [number(&v[path.outputs[0]]), number(&v[path.outputs[1]])])
    }
    let x = outputs(original, a);
    let y = outputs(mutant, b);
    let s = Solver::new();
    let pre_a = formula(&original.pre, a);
    let pre_b = formula(&mutant.pre, b);
    s.assert(&pre_a);
    s.assert(&pre_b);
    if !pre_a.eq(&pre_b).simplify().as_bool().unwrap_or(false) {
        match solve(&s, a, until) {
            Answer::Unsat => {
                return json!({"status":"INCONCLUSIVE","reason":"Disjoint input domains"});
            }
            Answer::Sat(_) => (),
            other => return diagnostic(other),
        }
    }
    s.assert(Bool::or(&[x[0].ne(&y[0]), x[1].ne(&y[1])]).simplify());
    match solve(&s, a, until) {
        Answer::Unsat => json!({"status":"EQUIVALENT"}),
        Answer::Sat(input) => match (concrete(original, &input), concrete(mutant, &input)) {
            (Some(old), Some(new)) if old != new => {
                json!({"status":"SURVIVED","input":{"amount":number(&input[0]),"rate":number(&input[1])},"original":old,"mutant":new})
            }
            _ => json!({"status":"UNKNOWN","reason":"Difference did not replay"}),
        },
        other => diagnostic(other),
    }
}
pub mod compare;
