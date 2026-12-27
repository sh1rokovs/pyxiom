mod changes;
mod mcp;
mod server;
use clap::{Parser, Subcommand, ValueEnum};
use pyxiom::{frontend, solver};
use serde_json::{Value, json};
use std::{
    fs,
    path::{Path, PathBuf},
    process::ExitCode,
    time::Duration,
};

#[derive(Subcommand)]
enum Command {
    /// Review bounded payment rules inferred from confirmed examples.
    Generalize {
        file: PathBuf,
        #[arg(long, default_value = "split_payment")]
        function: String,
        #[arg(long)]
        approve: Option<String>,
        #[arg(long)]
        revision: Option<String>,
        #[arg(long)]
        write: bool,
    },
    /// Compare Git base and worktree, including the entire contract surface.
    #[command(alias = "verify")]
    Compare {
        file: Option<String>,
        /// Maximum parallel files; one solver context per worker.
        #[arg(long,default_value_t=4,value_parser=clap::value_parser!(u32).range(1..=16))]
        jobs: u32,
        #[arg(long, value_parser=["json"],default_value="json")]
        format: String,
        #[arg(long, alias = "diff", default_value = "HEAD")]
        base: String,
        #[arg(long)]
        function: Option<String>,
        #[arg(long, default_value_t = 5000)]
        timeout_ms: u32,
    },
    /// Enable a reviewed aggregation on the next import.
    Activate {
        manifest: PathBuf,
        #[arg(long)]
        approve: String,
        /// Compare every eligible batch and always serve the Python result.
        #[arg(long)]
        shadow: bool,
        /// Automatically progress from full shadow checking to 1, 10, 50 and 100 percent Rust.
        #[arg(long, conflicts_with = "shadow")]
        rollout: bool,
    },
    /// Inspect the shared rollout counters and stop reason.
    RolloutStatus {
        manifest: PathBuf,
        #[arg(long)]
        id: String,
    },
    /// Remove an intact activation block, preserving unrelated edits.
    Rollback {
        manifest: PathBuf,
        #[arg(long)]
        id: String,
    },
    /// Rank payment entries and race verified Python variants against native Rust.
    Accelerate {
        path: PathBuf,
        /// Trusted cProfile stats from a representative run.
        #[arg(long)]
        profile: Option<PathBuf>,
        /// Execute this trusted Python script once under cProfile.
        #[arg(long, conflicts_with = "profile")]
        workload: Option<PathBuf>,
        #[arg(long)]
        inputs: Option<PathBuf>,
        /// Keep per-function artifacts in a new directory.
        #[arg(long)]
        out: Option<PathBuf>,
        #[arg(long, default_value_t=5,value_parser=clap::value_parser!(u32).range(1..))]
        top: u32,
    },
    /// Prove candidate optimizations and measure them locally with CPython 3.12-3.14.
    Optimize {
        file: PathBuf,
        #[arg(long, default_value = "split_payment")]
        function: String,
        #[arg(long)]
        inputs: Option<PathBuf>,
        #[arg(long)]
        approve: Option<String>,
        #[arg(long)]
        write: bool,
        #[arg(long, default_value_t = 5000)]
        timeout_ms: u32,
    },
    /// Build an experimental CPython 3.12-3.14 extension from a proved payment entry.
    Native {
        file: PathBuf,
        #[arg(long, default_value = "split_payment")]
        function: String,
        #[arg(long)]
        out: PathBuf,
    },
    Check(Args),
    Prove(Args),
    /// Test contract sensitivity with in-memory implementation mutants.
    Mutate(Args),
    /// Ask which of several contract-compliant payment outcomes is intended.
    Clarify(Args),
    /// Preview confirmed contracts and unittest cases, or apply with --write.
    Record {
        file: PathBuf,
        #[arg(long)]
        answers: PathBuf,
        #[arg(long, default_value = "split_payment")]
        function: String,
        #[arg(long)]
        revision: Option<String>,
        #[arg(long)]
        write: bool,
    },
    /// Serve newline-delimited JSON over stdin/stdout until EOF.
    Serve,
    /// Expose read-only MCP tools over stdio.
    Mcp {
        #[arg(long, default_value = ".")]
        root: PathBuf,
    },
}
#[derive(Clone, ValueEnum)]
enum Format {
    Json,
    Text,
}

#[derive(Parser)]
#[command(
    version,
    about = "Verify Python contracts, report counterexamples to coding agents, and benchmark optimizations"
)]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

#[derive(clap::Args)]
struct Args {
    file: PathBuf,
    #[arg(long, default_value = "split_payment")]
    function: String,
    #[arg(long, default_value_t = 5000)]
    timeout_ms: u32,
    #[arg(long, value_enum, default_value = "json")]
    format: Format,
}

fn single(args: &Args, file: &Path, check: bool) -> Value {
    let report = analyze(args, file, check);
    decorate(report, file, &args.function)
}

fn analyze(args: &Args, file: &Path, check: bool) -> Value {
    let raw = match fs::read_to_string(file) {
        Ok(s) => s,
        Err(e) => return json!({"status":"ERROR","reason":e.to_string()}),
    };
    let source = raw.replace("\r\n", "\n");
    match frontend::parse(&source, &args.function) {
        Err(e) => failure(e),
        Ok(p) => evaluate(&p, file, &args.function, args.timeout_ms, check),
    }
}

fn failure(error: frontend::Failure) -> Value {
    match error {
        frontend::Failure::Invalid(s) => json!({"status":"INVALID_CONTRACT","reason":s}),
        frontend::Failure::Unsupported(s) => json!({"status":"UNSUPPORTED","reason":s}),
    }
}

fn evaluate(
    p: &pyxiom::ir::Program,
    file: &Path,
    function: &str,
    timeout_ms: u32,
    check: bool,
) -> Value {
    let report = if check {
        json!({"status":"CHECKED"})
    } else {
        solver::prove(p, Duration::from_millis(timeout_ms.into()))
    };
    locate(report, p, file, function)
}

fn locate(mut report: Value, p: &pyxiom::ir::Program, file: &Path, function: &str) -> Value {
    let first = p.properties[0].site;
    let single_return = p.properties.iter().all(|prop| prop.site == first)
        && !p
            .checks
            .iter()
            .any(|prop| prop.kind == "missing_return" && prop.function == function);
    let line = report
        .as_object_mut()
        .unwrap()
        .remove("failure_line")
        .filter(|l| l.is_number())
        .unwrap_or(json!(if single_return { first } else { p.line }));
    if single_return {
        report["return_line"] = json!(first);
    }
    report["location"] = json!({"file":file,"line":line});
    report["requires"] = json!(p.requires);
    report
}

fn decorate(mut report: Value, file: &Path, function: &str) -> Value {
    report["schema_version"] = json!(1);
    report["assumptions"] = json!(["exact_builtin_int"]);
    report["file"] = json!(file.to_string_lossy());
    let module = file.file_stem().unwrap_or_default().to_string_lossy();
    report["symbol"] = json!(format!("{module}.{function}"));
    report
}

fn collect(dir: &Path, files: &mut Vec<PathBuf>) -> std::io::Result<()> {
    for entry in fs::read_dir(dir)? {
        let entry = entry?;
        let kind = entry.file_type()?;
        let path = entry.path();
        if kind.is_dir() {
            collect(&path, files)?;
        } else if kind.is_file()
            && path.extension().is_some_and(|e| e == "py")
            && !pyxiom::answers::is_generated_test(&path)
        {
            files.push(path);
        }
    }
    Ok(())
}

fn run(args: &Args, check: bool) -> Value {
    if !check || !args.file.is_dir() {
        return single(args, &args.file, check);
    }
    let mut files = vec![];
    if let Err(e) = collect(&args.file, &mut files) {
        return json!({"schema_version":1,"status":"ERROR","reason":e.to_string()});
    }
    if files.is_empty() {
        return json!({"schema_version":1,"status":"ERROR","reason":"No Python files"});
    }
    files.sort();
    let reports: Vec<_> = files.iter().map(|file| single(args, file, check)).collect();
    let status = if reports.iter().any(|r| r["status"] == "ERROR") {
        "ERROR"
    } else if reports.iter().all(|r| r["status"] == "CHECKED") {
        "CHECKED"
    } else {
        "FAILED"
    };
    json!({"schema_version":1,"status":status,"files":reports})
}

fn print_text(report: &Value) {
    if let Some(files) = report["files"].as_array() {
        for file in files {
            print_text(file);
        }
        return;
    }
    println!(
        "{} {}",
        report["file"].as_str().unwrap_or_default(),
        report["status"].as_str().unwrap()
    );
    if let Some(reason) = report["reason"].as_str() {
        println!("{reason}");
    }
    if let Some(props) = report["properties"].as_object() {
        for (key, p) in props {
            println!("  {key}: {}", p["status"].as_str().unwrap());
            if let Some(input) = p.get("input") {
                println!("    input {input}");
                if let Some(result) = p.get("result") {
                    println!("    result {result}");
                }
                if let Some(path) = p["path"].as_array() {
                    for step in path {
                        let line = &step["line"];
                        if let Some(test) = step["condition"].as_str() {
                            println!("    line {line}  {test} -> {}", step["taken"]);
                        } else if let Some(name) = step["call"].as_str() {
                            println!("    line {line}  call {name}");
                        } else if let Some(name) = step["return"].as_str() {
                            println!("    line {line}  return from {name}");
                        }
                    }
                }
            }
            if let Some(reason) = p["reason"].as_str() {
                println!("    {reason}");
            }
        }
    }
}

fn main() -> ExitCode {
    let command = Cli::parse().command;
    let clarifying = matches!(command, Command::Clarify(_));
    let (args, check) = match command {
        Command::Compare {
            jobs,
            format: _,
            file,
            base,
            function,
            timeout_ms,
        } => {
            let run = || -> Result<Value, String> {
                let root = std::env::current_dir().map_err(|e| e.to_string())?;
                let sha = changes::commit(&root, &base)?;
                let compare = |file: &str| {
                    changes::compare_file(&root, &sha, file, function.as_deref(), timeout_ms)
                };
                if let Some(file) = file {
                    return compare(&file);
                }
                let files = changes::changed(&root, &sha)?;
                let mut reports = std::collections::BTreeMap::new();
                // Bounded parallelism, deterministic reports regardless of scheduling.
                let next = std::sync::atomic::AtomicUsize::new(0);
                std::thread::scope(|scope| -> Result<(), String> {
                    let mut workers = vec![];
                    for _ in 0..files.len().min(jobs as usize) {
                        workers.push(
                            std::thread::Builder::new()
                                .stack_size(8 * 1024 * 1024)
                                .spawn_scoped(scope, || {
                                    let mut batch = vec![];
                                    while let Some(file) = files.get(
                                        next.fetch_add(1, std::sync::atomic::Ordering::Relaxed),
                                    ) {
                                        let report = compare(file).unwrap_or_else(
                                            |e| json!({"status":"ERROR","reason":e}),
                                        );
                                        batch.push((file, report));
                                    }
                                    batch
                                })
                                .map_err(|e| e.to_string())?,
                        );
                    }
                    for worker in workers {
                        reports.extend(worker.join().map_err(|_| "Comparison worker failed")?);
                    }
                    Ok(())
                })?;
                let status = [
                    "BLOCKED",
                    "ERROR",
                    "INCONCLUSIVE",
                    "REVIEW_REQUIRED",
                    "CHANGED",
                ]
                .into_iter()
                .find(|s| reports.values().any(|v| v["status"] == *s))
                .unwrap_or(if reports.is_empty() {
                    "NO_CHANGES"
                } else {
                    "EQUIVALENT"
                });
                Ok(json!({"base":sha,"status":status,"files":reports}))
            };
            let mut result = run().unwrap_or_else(|e| json!({"status":"ERROR","reason":e}));
            result["schema_version"] = json!(1);
            println!("{result:#}");
            return match result["status"].as_str() {
                Some("EQUIVALENT" | "NO_CHANGES") => ExitCode::SUCCESS,
                Some("ERROR") => ExitCode::from(2),
                _ => ExitCode::from(1),
            };
        }
        Command::Activate {
            ref manifest,
            ref approve,
            ..
        }
        | Command::RolloutStatus {
            ref manifest,
            id: ref approve,
        }
        | Command::Rollback {
            ref manifest,
            id: ref approve,
        } => {
            use pyxiom::activation::Mode;
            let mode = match command {
                Command::Rollback { .. } => Mode::Rollback,
                Command::RolloutStatus { .. } => Mode::Status,
                Command::Activate { shadow: true, .. } => Mode::Shadow,
                Command::Activate { rollout: true, .. } => Mode::Rollout,
                _ => Mode::Direct,
            };
            return match pyxiom::activation::change(manifest, approve, mode) {
                Ok(report) => {
                    println!("{report:#}");
                    ExitCode::SUCCESS
                }
                Err(reason) => {
                    println!("{}", json!({"status":"ERROR","reason":reason}));
                    ExitCode::from(2)
                }
            };
        }
        Command::Accelerate {
            path,
            profile,
            workload,
            inputs,
            out,
            top,
        } => {
            let run = || -> Result<Value, String> {
                if path.is_symlink() {
                    return Err("Expected non-symlink input".into());
                }
                let mut files = Vec::new();
                if path.is_dir() {
                    collect(&path, &mut files).map_err(|e| e.to_string())?;
                } else if path.is_file() {
                    files.push(path);
                } else {
                    return Err("Expected file or directory".into());
                }
                files.sort();
                pyxiom::accelerate::run(
                    files,
                    profile.as_deref(),
                    workload.as_deref(),
                    inputs.as_deref(),
                    out.as_deref(),
                    top as usize,
                )
            };
            return match run() {
                Ok(plan) => {
                    println!("{plan:#}");
                    if plan["status"] == "NO_TARGETS" {
                        ExitCode::from(1)
                    } else {
                        ExitCode::SUCCESS
                    }
                }
                Err(e) => {
                    println!("{}", json!({"status":"ERROR","reason":e}));
                    ExitCode::from(2)
                }
            };
        }
        Command::Native {
            file,
            function,
            out,
        } => {
            return match pyxiom::native::build(&file, &function, &out) {
                Ok(result) => {
                    println!("{result:#}");
                    ExitCode::SUCCESS
                }
                Err(reason) => {
                    println!("{}", json!({"status":"ERROR","reason":reason}));
                    ExitCode::from(2)
                }
            };
        }
        Command::Optimize {
            file,
            function,
            inputs,
            approve,
            write,
            timeout_ms,
        } => {
            return match pyxiom::optimize::optimize(
                &file,
                &function,
                inputs.as_deref(),
                approve.as_deref(),
                write,
                timeout_ms,
            ) {
                Ok(plan) => {
                    println!("{plan:#}");
                    ExitCode::SUCCESS
                }
                Err(reason) => {
                    println!("{}", json!({"status":"ERROR","reason":reason}));
                    ExitCode::from(2)
                }
            };
        }
        Command::Generalize {
            file,
            function,
            approve,
            revision,
            write,
        } => {
            return match pyxiom::answers::rules::generalize(
                &file,
                &function,
                approve.as_deref(),
                revision.as_deref(),
                write,
            ) {
                Ok(plan) => {
                    println!("{plan:#}");
                    ExitCode::SUCCESS
                }
                Err(reason) => {
                    println!("{}", json!({"status":"ERROR","reason":reason}));
                    ExitCode::from(2)
                }
            };
        }
        Command::Record {
            file,
            answers,
            function,
            revision,
            write,
        } => {
            return match pyxiom::answers::record(
                &file,
                &function,
                &answers,
                revision.as_deref(),
                write,
            ) {
                Ok(plan) => {
                    println!("{plan:#}");
                    ExitCode::SUCCESS
                }
                Err(reason) => {
                    println!("{}", json!({"status":"ERROR","reason":reason}));
                    ExitCode::from(2)
                }
            };
        }
        Command::Mutate(args) | Command::Clarify(args) => {
            let analyze = if clarifying {
                pyxiom::mutation::clarify
            } else {
                pyxiom::mutation::audit
            };
            let report = match fs::read_to_string(&args.file) {
                Ok(source) => analyze(
                    &source,
                    &args.function,
                    Duration::from_millis(args.timeout_ms.into()),
                    !clarifying,
                ),
                Err(e) => json!({"status":"ERROR","reason":e.to_string()}),
            };
            let report = decorate(report, &args.file, &args.function);
            match args.format {
                Format::Json => println!("{report:#}"),
                Format::Text => {
                    print_text(&report);
                    for key in [
                        "total",
                        "killed",
                        "survived",
                        "equivalent",
                        "unresolved",
                        "skipped",
                        "score",
                    ] {
                        if let Some(v) = report.get(key) {
                            println!("{key} {v}");
                        }
                    }
                    if let Some(items) = report["questions"].as_array() {
                        for item in items {
                            println!(
                                "{} (строки {})",
                                item["question"].as_str().unwrap(),
                                item["lines"]
                            );
                        }
                    }
                    if let Some(items) = report["mutants"].as_array() {
                        for item in items.iter().filter(|m| m["status"] == "SURVIVED") {
                            println!("{item}");
                        }
                    }
                }
            }
            return ExitCode::from(match report["status"].as_str() {
                Some("DETECTED") => 0,
                Some("ERROR") => 2,
                _ => 1,
            });
        }
        Command::Check(args) => (args, true),
        Command::Prove(args) => (args, false),
        command => {
            let result = match command {
                Command::Serve => server::serve(),
                Command::Mcp { root } => mcp::serve(&root),
                _ => unreachable!(),
            };
            return match result {
                Ok(()) => ExitCode::SUCCESS,
                Err(e) => {
                    eprintln!("{e}");
                    ExitCode::from(2)
                }
            };
        }
    };
    let report = run(&args, check);
    let status = report["status"].as_str().unwrap();
    match args.format {
        Format::Json => println!("{report:#}"),
        Format::Text => print_text(&report),
    }
    ExitCode::from(match status {
        "PROVED" | "CHECKED" => 0,
        "ERROR" => 2,
        _ => 1,
    })
}
