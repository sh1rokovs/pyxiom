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
    let p = frontend::parse(include_str!("../../benches/tiered.py"), "split_payment").unwrap();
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
    let p = frontend::parse(include_str!("../../examples/correct.py"), "split_payment").unwrap();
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
    let p = frontend::parse(include_str!("../../examples/correct.py"), "split_payment").unwrap();
    let report = witness(&p, &[&p.properties[0]], [101.into(), 10.into()]);
    assert_eq!(report["status"], "UNKNOWN");
}
