//! Prove the reduction independently of the scalar kernel. Both sides consume
//! the same ordered pair of outputs at each step, with no other live state.
use crate::optimize::worker;
use serde_json::{Value, json};
use std::{
    fs,
    path::{Path, PathBuf},
};
use z3::{
    SatResult, Solver,
    ast::{Bool, Int},
};

fn equivalent(steps: &[[usize; 2]]) -> bool {
    let sums = [Int::new_const("sum0"), Int::new_const("sum1")];
    let row = [Int::new_const("row0"), Int::new_const("row1")];
    // The recognizer checks that both initial states are (0, 0). Search
    // for a counterexample to preservation of equality for arbitrary prefixes.
    let mut next = sums.clone();
    for &[dst, src] in steps {
        if dst > 1 || src > 1 {
            return false;
        }
        next[dst] = &next[dst] + &row[src];
    }
    let solver = Solver::new();
    solver.assert(Bool::or(&[
        next[0].ne(&sums[0] + &row[0]),
        next[1].ne(&sums[1] + &row[1]),
    ]));
    solver.check() == SatResult::Unsat
}

pub(crate) fn find(
    files: &[PathBuf],
    file: &Path,
    name: &str,
    raw: &str,
    samples: &[Value],
    dir: &Path,
    keep: bool,
) -> Result<Value, String> {
    let source = raw.replace("\r\n", "\n");
    let module = file
        .file_stem()
        .and_then(|x| x.to_str())
        .ok_or("Invalid filename")?;
    let mut callers = vec![];
    for path in files {
        if path != file
            && path.parent() == file.parent()
            && let Ok(text) = fs::read_to_string(path)
            && text.contains("for")
            && text.contains(module)
        {
            callers.push(json!({"file":path,"source":text}));
        }
    }
    let mut accepted = vec![];
    let mut rejected = vec![];
    if !callers.is_empty() {
        let result = worker(json!({"action":"aggregate","module":module,"source":source,
            "name":name,"samples":samples,"library":dir.join("native").join(crate::native::MODULE),
            "callers":callers}))?;
        rejected = serde_json::from_value(result["rejected"].clone()).map_err(|e| e.to_string())?;
        for mut item in result["found"]
            .as_array()
            .ok_or("Missing reductions")?
            .iter()
            .cloned()
        {
            let code = item["code"].take();
            item.as_object_mut().unwrap().remove("code");
            let steps: Vec<[usize; 2]> =
                serde_json::from_value(item["steps"].clone()).map_err(|e| e.to_string())?;
            if !equivalent(&steps) {
                item["reason"] = json!("Reduction step is not equivalent");
                rejected.push(item);
                continue;
            }
            item["reduction"] = json!("EQUIVALENT");
            if keep {
                let output = dir.join(format!("aggregate_{:03}.py", accepted.len() + 1));
                fs::write(&output, code.as_str().ok_or("Missing wrapper")?)
                    .map_err(|e| e.to_string())?;
                item["output"] = json!(output);
                if item["timing"]["accepted"] == true {
                    use sha2::{Digest, Sha256};
                    let revision = format!("{:x}", Sha256::digest(raw));
                    item["activation"] =
                        crate::activation::prepare(&item, file, &revision, name, &output)?;
                }
            }
            accepted.push(item);
        }
    }
    Ok(json!({"accepted":accepted,"rejected":rejected}))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn induction_uses_output_order_and_multiplicity() {
        assert!(equivalent(&[[1, 1], [0, 0]]));
        assert!(!equivalent(&[[0, 1], [1, 0]]));
        assert!(!equivalent(&[[0, 0], [0, 0]]));
    }
}
