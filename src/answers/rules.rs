//! Bounded interpolation from recorded answers. Compatibility is not approval.
use super::*;
use std::collections::BTreeSet;

const BASES: &[&str] = &[
    "0",
    "amount * rate // 100",
    "(amount * rate + 50) // 100",
    "(amount * rate + 99) // 100",
    "(amount * rate + 49 + (amount * rate // 100 - 2 * (amount * rate // 200))) // 100",
    "(amount * rate + 250) // 500 * 5",
    "amount",
];
type Point = (i64, i64, i64);

fn ranges(points: &[Point], limited: &mut bool) -> Vec<(usize, i128, [i64; 4])> {
    let mut ranges = BTreeSet::new();
    for &(a, r, _) in points {
        for &(b, s, _) in points {
            let bounds = [a.min(b), a.max(b), r.min(s), r.max(s)];
            let [l, h, u, v] = bounds;
            let width = i128::from(h) - i128::from(l) + 1;
            let height = i128::from(v) - i128::from(u) + 1;
            if width > 65536 || height > 65536 || width * height > 65536 {
                *limited = true;
                continue;
            }
            let count = points
                .iter()
                .filter(|&&(x, y, _)| (l..=h).contains(&x) && (u..=v).contains(&y))
                .count();
            if width * height > count as i128 {
                ranges.insert((count, width * height, bounds));
            }
        }
    }
    ranges.into_iter().rev().collect()
}

// Evaluate the hypothetical implementation, never the buggy body. The
// resulting vector is also an exact equivalence key inside this rectangle.
fn predictions(p: &ir::Program, [l, h, u, v]: [i64; 4]) -> Option<Vec<i128>> {
    let out = p.properties.first()?.outputs[1];
    let mut fees = Vec::new();
    for a in l..=h {
        for r in u..=v {
            let values = p.replay([a.into(), r.into()]);
            if !ir::holds(&p.pre, &values)
                || p.properties
                    .iter()
                    .any(|prop| !ir::holds(&prop.condition, &values))
            {
                return None;
            }
            fees.push(i128::try_from(&values[out]).ok()?);
        }
    }
    Some(fees)
}

pub fn propose(raw: &str, name: &str) -> Result<Value, String> {
    let source = raw.replace("\r\n", "\n");
    let (offset, end, clauses) = frontend::with_module(&source, |m| m.answer_site(name))
        .map_err(|e| format!("{e:?}"))?
        .ok_or("Unsupported payment function")?;
    let table = existing(&clauses)?;
    if table.len() > 64 {
        return Err("At most 64 examples supported".into());
    }
    let mut points = Vec::new();
    let int = |x: &BigInt| i64::try_from(x).map_err(|_| "Expected i64 examples");
    for ((a, r), [x, y]) in &table {
        if x + y != *a {
            return Err("Answers must conserve amount".into());
        }
        points.push((int(a)?, int(r)?, int(y)?));
    }
    let mut proposals = Vec::new();
    let mut disagreements = Vec::new();
    let mut budget = 500_000;
    let mut limited = false;
    let probe = |expr: &str| {
        let mut trial = source.clone();
        trial.replace_range(offset..end, &format!("return amount - ({expr}), {expr}"));
        frontend::parse(&trial, name).map_err(|e| format!("{e:?}"))
    };
    let mut bases = Vec::new();
    if points.len() >= 2 {
        for base in BASES {
            let p = probe(base)?;
            let out = p.properties[0].outputs[1];
            let residuals = points
                .iter()
                .map(|&(a, r, f)| BigInt::from(f) - &p.replay([a.into(), r.into()])[out])
                .collect::<Vec<_>>();
            bases.push((*base, residuals));
        }
    }
    'search: for (count, area, bounds) in ranges(&points, &mut limited) {
        let [l, h, u, v] = bounds;
        let support: Vec<_> = points
            .iter()
            .copied()
            .filter(|&(a, r, _)| (l..=h).contains(&a) && (u..=v).contains(&r))
            .collect();
        let guard = format!("{l} <= amount <= {h} and {u} <= rate <= {v}");
        // Approved rules determine both outputs. An alternative fitting that
        // entire rectangle would only restate the same requirement.
        let prefix = format!("not ({guard}) or (result[1] == ");
        if clauses["ensures"].as_array().unwrap().iter().any(|c| {
            c["id"].as_str().unwrap().starts_with("pyxiom_rule_")
                && c["condition"].as_str().unwrap().starts_with(&prefix)
        }) {
            continue;
        }
        let mut seen = Vec::<(String, Vec<i128>)>::new();
        let width = (v - u + 1) as usize;
        let input = |i: usize| (l + (i / width) as i64, u + (i % width) as i64);
        let unseen = (0..area as usize)
            .find(|&i| {
                let (a, r) = input(i);
                !table.contains_key(&(a.into(), r.into()))
            })
            .expect("rectangle includes unseen inputs");
        for (base, residuals) in &bases {
            let mut matching = points
                .iter()
                .zip(residuals)
                .filter(|&(&(a, r, _), _)| (l..=h).contains(&a) && (u..=v).contains(&r));
            let (_, delta) = matching.next().unwrap();
            if matching.any(|(_, d)| d != delta) {
                continue;
            }
            let expr = if *base == "0" {
                delta.to_string()
            } else if *delta == BigInt::from(0) {
                base.to_string()
            } else {
                format!("({base}) + ({delta})")
            };
            let condition = format!(
                "not ({guard}) or (result[1] == {expr} and result[0] == amount - result[1])"
            );
            let hash = format!("{:x}", Sha256::digest(format!("{name}:{condition}")));
            let id = format!("pyxiom_rule_{}", &hash[..16]);
            if clauses["ensures"]
                .as_array()
                .unwrap()
                .iter()
                .any(|c| c["id"] == id)
            {
                continue;
            }
            if proposals.len() >= 12 || budget < area {
                limited = true;
                break 'search;
            }
            budget -= area;
            let Some(fees) = predictions(&probe(&expr)?, bounds) else {
                continue;
            };
            if seen.iter().any(|(_, prior)| *prior == fees) {
                continue;
            }
            if let Some((other, prior)) = seen.first()
                && let Some(i) = prior.iter().zip(&fees).position(|(a, b)| a != b)
            {
                let (a, r) = input(i);
                disagreements.push(json!({
                    "amount":a, "rate":r,
                    "options":[{"id":other,"fee":prior[i]},{"id":id,"fee":fees[i]}],
                    "question":format!("При сумме {a} и ставке {r} комиссия равна {}, {} или другому значению?",prior[i],fees[i])
                }));
            }
            let (a, r) = input(unseen);
            let example = json!([a, r, fees[unseen]]);
            seen.push((id.clone(), fees));
            proposals.push(json!({
                "id": id,
                "fee": expr,
                "condition": condition,
                "range": {"amount":[l,h], "rate":[u,v]},
                "support": support,
                "new_inputs": area - count as i128,
                "example": example,
                "question": format!("Для всех сумм {l}..{h} и ставок {u}..{v} комиссия равна {expr}, а выплата равна сумме за вычетом комиссии?")
            }));
        }
    }
    Ok(json!({
        "revision":format!("{:x}",Sha256::digest(raw)),
        "examples":points.len(),
        "proposals":proposals,
        "disagreements":disagreements,
        "limited":limited,
        "status":if proposals.is_empty(){"NO_RULES"}else{"REVIEW_REQUIRED"}
    }))
}

pub fn generalize(
    file: &Path,
    name: &str,
    approve: Option<&str>,
    revision: Option<&str>,
    write: bool,
) -> Result<Value, String> {
    if file.is_symlink() || !file.is_file() {
        return Err("Expected regular file".into());
    }
    let raw = fs::read_to_string(file).map_err(|e| e.to_string())?;
    let plan = propose(&raw, name)?;
    if revision.is_some_and(|r| plan["revision"] != r) {
        return Err("Stale revision".into());
    }
    let Some(id) = approve else {
        if write {
            return Err("Expected --approve ID and --revision SHA".into());
        }
        return Ok(plan);
    };
    if revision.is_none() {
        return Err("Expected --revision SHA".into());
    }
    let rule = plan["proposals"]
        .as_array()
        .unwrap()
        .iter()
        .find(|x| x["id"] == id)
        .ok_or("Unknown or already approved proposal")?;
    let source = raw.replace("\r\n", "\n");
    let (offset, _, _) = frontend::with_module(&source, |m| m.answer_site(name))
        .map_err(|e| format!("{e:?}"))?
        .ok_or("Missing function")?;
    let indent = source[..offset].rsplit('\n').next().unwrap();
    let newline = if raw.contains("\r\n") { "\r\n" } else { "\n" };
    let pos = raw
        .split_inclusive('\n')
        .take(source[..offset].matches('\n').count())
        .map(str::len)
        .sum::<usize>()
        + indent.len();
    let mut output = raw.clone();
    output.insert_str(
        pos,
        &format!(
            "#@ ensures {id}: {}{newline}{indent}",
            rule["condition"].as_str().unwrap()
        ),
    );
    frontend::parse(&output.replace("\r\n", "\n"), name).map_err(|e| format!("{e:?}"))?;
    if !write {
        return Ok(json!({"status":"PREPARED","source":output,"id":id}));
    }
    if fs::read_to_string(file).map_err(|e| e.to_string())? != raw {
        return Err("Stale revision".into());
    }
    replace(file, &output)?;
    Ok(json!({"status":"RECORDED","id":id,"revision":format!("{:x}",Sha256::digest(output))}))
}
