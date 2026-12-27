//! Compare contract relations independently from implementation equivalence.
use super::*;
use crate::frontend::{self, Module, Spec};
use std::collections::BTreeMap;

fn guard(old: &Spec, new: &Spec, until: Instant) -> Value {
    if old.args != new.args || old.arity != new.arity {
        return json!({"status":"BLOCKED","reason":"SIGNATURE_CHANGED"});
    }
    let vars: Vec<_> = (0..(old.args.len() + old.arity).max(2))
        .map(|i| Int::new_const(format!("slot{i}")))
        .collect();
    let a = symbolic_with(&old.ops, vars.clone());
    let b = symbolic_with(&new.ops, vars.clone());
    let before = formula(&old.pre, &a);
    let after = formula(&new.pre, &b);
    let mut events = vec![];
    let mut status = "UNCHANGED";
    let solver = Solver::new();
    let mut check = |goal: Bool, kind: &str, key: &str, block: bool| -> Result<(), Value> {
        if goal.simplify().as_bool() == Some(false) {
            return Ok(());
        }
        solver.reset();
        solver.assert(goal);
        match solve(&solver, &vars, until) {
            Answer::Unsat => Ok(()),
            Answer::Sat(_) => {
                let model = solver.get_model().unwrap();
                let values: Vec<_> = vars
                    .iter()
                    .map(|v| model.eval(v, true).and_then(numeral).map(|n| number(&n)))
                    .collect();
                let input: BTreeMap<_, _> = old.args.iter().zip(&values).collect();
                let mut event = json!({"kind":kind,"input":input});
                if !key.is_empty() {
                    event["id"] = json!(key);
                    event["result"] = json!(&values[old.args.len()..old.args.len() + old.arity]);
                }
                events.push(event);
                if block {
                    status = "BLOCKED"
                } else if status != "BLOCKED" {
                    status = "REVIEW_REQUIRED";
                }
                Ok(())
            }
            other => Err(diagnostic(other)),
        }
    };
    let common = Bool::and(&[&before, &after]);
    let mut compare = || -> Result<(), Value> {
        check(
            Bool::and(&[&before, &after.not()]),
            "DOMAIN_NARROWED",
            "",
            true,
        )?;
        check(
            Bool::and(&[&after, &before.not()]),
            "DOMAIN_EXPANDED",
            "",
            false,
        )?;
        for (key, c) in &old.post {
            if let Some(d) = new.post.get(key) {
                let x = formula(c, &a);
                let y = formula(d, &b);
                check(Bool::and(&[&common, &y, &x.not()]), "WEAKENED", key, true)?;
                check(
                    Bool::and(&[&common, &x, &y.not()]),
                    "STRENGTHENED",
                    key,
                    false,
                )?;
            }
        }
        Ok(())
    };
    if let Err(error) = compare() {
        return error;
    }
    for id in old.post.keys().filter(|id| !new.post.contains_key(*id)) {
        events.push(json!({"kind":"REMOVED","id":id}));
        status = "BLOCKED";
    }
    for id in new.post.keys().filter(|id| !old.post.contains_key(*id)) {
        events.push(json!({"kind":"ADDED","id":id}));
        if status != "BLOCKED" {
            status = "REVIEW_REQUIRED";
        }
    }
    json!({"status":status,"changes":events})
}

fn behavior(
    old: &Module,
    new: &Module,
    name: &str,
    has_post: bool,
    until: Instant,
) -> Result<Value, frontend::Failure> {
    let (b, used) = new.lower_entry(name, false)?;
    let current = symbolic(&b);
    // Matching every reachable definition also covers calls through helpers.
    // The current obligations still have to be discharged on identical code.
    let same = used
        .iter()
        .all(|n| old.definition(n).map(|x| x.0) == new.definition(n).map(|x| x.0));
    let baseline = if same {
        None
    } else {
        let (a, _) = old.lower_entry(name, false)?;
        let previous = symbolic(&a);
        let safe = obligations(&a, &previous, until, false);
        if safe["status"] != "PROVED" {
            return Ok(json!({"status":"INCONCLUSIVE","baseline":safe}));
        }
        Some((a, previous))
    };
    let proof = obligations(&b, &current, until, true);
    // A postcondition failure still leaves concrete execution well defined.
    // A failed call obligation or missing return does not.
    if proof["status"] != "PROVED"
        && (proof["status"] != "DISPROVED" || proof.get("reason").is_some())
    {
        return Ok(json!({"status":"INCONCLUSIVE","current":proof}));
    }
    let mut diff = match baseline {
        Some((a, previous)) => difference_with(&a, &b, &previous, &current, until),
        None => json!({"status":"EQUIVALENT"}),
    };
    if diff["status"] == "SURVIVED" {
        diff["status"] = json!("CHANGED");
        diff["current"] = diff.as_object_mut().unwrap().remove("mutant").unwrap();
    }
    if proof["status"] == "DISPROVED" {
        diff["current_proof"] = json!("DISPROVED");
        diff["violations"] = proof["properties"].clone();
    } else {
        diff["current_proof"] = json!(if has_post {
            "PROVED"
        } else {
            "NO_POSTCONDITIONS"
        });
    }
    Ok(diff)
}

fn modules(
    old: &Module,
    new: &Module,
    only: Option<&str>,
    until: Instant,
) -> Result<Value, frontend::Failure> {
    let before = old.specs()?;
    let after = new.specs()?;
    let mut contracts = BTreeMap::new();
    let mut functions = BTreeMap::new();
    let mut status = "EQUIVALENT";
    let mut rank = 0;
    let mut update = |priority, label| {
        if priority > rank {
            rank = priority;
            status = label;
        }
    };
    for (name, a) in &before {
        let mut report = match after.get(name) {
            None => json!({"status":"BLOCKED","reason":"FUNCTION_REMOVED"}),
            Some(b) => guard(a, b, until),
        };
        match report["status"].as_str() {
            Some("UNCHANGED") => continue,
            Some("BLOCKED") => update(4, "BLOCKED"),
            Some("REVIEW_REQUIRED") => update(2, "REVIEW_REQUIRED"),
            _ => update(3, "INCONCLUSIVE"),
        }
        // Include both original and edited directives for review. In particular
        // a removed property has no current source location.
        report["original"] = json!(old.contracts(name));
        report["current"] = json!(new.contracts(name));
        contracts.insert(name, report);
    }
    for name in after.keys().filter(|n| !before.contains_key(*n)) {
        contracts.insert(
            name,
            json!({"status":"REVIEW_REQUIRED","reason":"FUNCTION_ADDED"}),
        );
        update(2, "REVIEW_REQUIRED");
    }
    let names = only
        .map(|n| vec![n.to_owned()])
        .unwrap_or_else(|| old.targets());
    if names.is_empty() {
        update(3, "INCONCLUSIVE");
    }
    for name in names {
        let has_post = after.get(&name).is_some_and(|spec| !spec.post.is_empty());
        let report = match behavior(old, new, &name, has_post, until) {
            Ok(v) => v,
            Err(e) => json!({"status":"UNSUPPORTED","reason":format!("{e:?}")}),
        };
        if report["current_proof"] == "DISPROVED" {
            update(4, "BLOCKED");
        }
        match report["status"].as_str() {
            Some("EQUIVALENT") => (),
            Some("CHANGED") => update(1, "CHANGED"),
            _ => update(3, "INCONCLUSIVE"),
        }
        functions.insert(name, report);
    }
    Ok(json!({"status":status,"contracts":contracts,"functions":functions}))
}

pub fn compare(old: &str, new: &str, only: Option<&str>, budget: Duration) -> Value {
    let until = Instant::now() + budget;
    frontend::with_module(&old.replace("\r\n", "\n"), |a| {
        frontend::with_module(&new.replace("\r\n", "\n"), |b| modules(a, b, only, until))?
    })
    .and_then(|v| v)
    .unwrap_or_else(|e| json!({"status":"INCONCLUSIVE","reason":format!("{e:?}")}))
}
