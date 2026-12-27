pub mod answers;
pub mod frontend;
pub mod ir;
pub mod mutation;
mod questions;
pub mod solver;

#[cfg(test)]
#[path = "../tests/rust/question.rs"]
mod question_tests;

// Canonical paths exchanged with Python must use the same Windows spelling
// as pathlib.resolve() and os.path.realpath(), including for cProfile keys.
#[cfg(windows)]
use dunce::canonicalize;
#[cfg(not(windows))]
use std::fs::canonicalize;

fn python() -> std::process::Command {
    let executable = std::env::var_os("PYXIOM_PYTHON")
        .unwrap_or_else(|| if cfg!(windows) { "python" } else { "python3" }.into());
    let mut command = std::process::Command::new(executable);
    command.args(["-I", "-X", "utf8"]);
    command
}

pub mod accelerate;
mod aggregate;
pub mod native;
pub mod optimize;

pub mod activation;
