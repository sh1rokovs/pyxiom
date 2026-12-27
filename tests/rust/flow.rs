use super::*;
use crate::frontend;

fn analyze(source: &str) -> Value {
    let p = frontend::parse(source, "split_payment").unwrap();
    prove(&p, Duration::from_secs(5))
}

#[test]
fn paths_through_helper_are_proved() {
    let report = analyze(include_str!("../../examples/branches.py"));
    assert_eq!(report["status"], "PROVED");
}

#[test]
fn failing_call_blocks_caller() {
    let report = analyze(include_str!("../../examples/bad_call.py"));
    assert_eq!(report["status"], "DISPROVED");
    assert!(report["properties"].get("conservation").is_none());
    let failure = &report["properties"]["commission.requires.3@19"];
    assert_eq!(failure["input"]["rate"], 0);
    assert_eq!(failure["path"][0]["taken"], false);
}

#[test]
fn successful_later_path_cannot_hide_failure() {
    let report = analyze(include_str!("../../examples/bad_branch.py"));
    assert_eq!(report["status"], "DISPROVED");
    assert_eq!(report["properties"]["conservation"]["line"], 18);
}
