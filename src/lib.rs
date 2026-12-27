pub mod answers;
pub mod frontend;
pub mod ir;
pub mod mutation;
mod questions;
pub mod solver;

#[cfg(test)]
mod question_tests {
    use super::questions;
    use serde_json::json;

    #[test]
    fn only_survivors_count_and_outputs_are_deduplicated() {
        let survivor = json!({"status":"SURVIVED","input":{"amount":100,"rate":3},
            "original":[97,3],"mutant":[96,4],"line":1,"byte":0,"from":"3","to":"4"});
        let mut other = survivor.clone();
        other["line"] = json!(2);
        other["mutant"] = json!([98, 2]);
        let edits = json!([survivor,survivor,other,{"status":"KILLED"},{"status":"TIMEOUT"},
                         {"status":"EQUIVALENT"},{"status":"UNKNOWN"}]);
        let (items, n) = questions::generate("3\n3\n", &edits, false);
        assert_eq!((n, items.len()), (1, 1));
        assert_eq!(items[0]["lines"], json!([1, 2]));
        assert_eq!(items[0]["alternatives"], json!([[96, 4], [98, 2]]));
        assert_eq!(items[0]["support"], 3);
        assert!(items[0].get("bytes").is_none());
    }

    #[test]
    fn prioritize_unseen_lines_and_keep_precise_numbers() {
        let mut edits = vec![];
        for amount in 10..20 {
            edits.push(json!({"status":"SURVIVED","input":{"amount":amount,"rate":1},
                "original":[amount-3,3],"mutant":[amount-4,4],"line":1,"byte":0,"from":"3","to":"4"}));
        }
        let huge = "12345678901234567890123456789012345678901234567890";
        let value = serde_json::from_str::<serde_json::Value>(huge).unwrap();
        edits.push(
            json!({"status":"SURVIVED","input":{"amount":value,"rate":1},
            "original":[value,0],"mutant":[0,value],"line":2,"byte":2,"from":"+","to":"-"}),
        );
        let (items, n) = questions::generate("3\n+\n", &json!(edits), true);
        assert_eq!((n, items.len()), (11, 5));
        assert_eq!(items[0]["lines"], json!([1]));
        assert_eq!(items[1]["bytes"], json!([2]));
        assert!(items[1]["question"].as_str().unwrap().contains(huge));
    }
}
// Canonical paths exchanged with Python must use the same Windows spelling
// as pathlib.resolve() and os.path.realpath(), including for cProfile keys.
#[cfg(windows)]
use dunce::canonicalize;
#[cfg(not(windows))]
use std::fs::canonicalize;

fn python() -> std::process::Command {
    let executable = std::env::var_os("PYXIOM_PYTHON").unwrap_or_else(|| {
        if cfg!(windows) {
            "python"
        } else {
            "python3.12"
        }
        .into()
    });
    let mut command = std::process::Command::new(executable);
    command.args(["-I", "-X", "utf8"]);
    command
}

pub mod accelerate;
mod aggregate;
pub mod native;
pub mod optimize;

pub mod activation;
