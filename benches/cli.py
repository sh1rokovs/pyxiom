"""Measure fresh processes from the repository root. Build both profiles first."""
import argparse
import hashlib
import json
import math
import platform
import random
import runpy
import statistics
import subprocess
import sys
import time
from pathlib import Path

CASES = {"correct": None, "rounding": "conservation", "wrong_rate": "fee",
         "branches": None, "bad_branch": "conservation", "bad_call": "commission.requires.3@19"}


def run(command, expected, failure):
    start = time.perf_counter_ns()
    proc = subprocess.run(command, capture_output=True, timeout=10)
    elapsed = (time.perf_counter_ns() - start) / 1e6
    if expected == "version":
        ok = proc.returncode == 0 and proc.stdout.startswith(b"pyxiom ")
    else:
        report = json.loads(proc.stdout)
        ok = report["status"] == expected and proc.returncode == int(expected == "DISPROVED")
        if failure:
            ok = ok and report["properties"][failure]["status"] == "DISPROVED"
    if not ok:
        raise RuntimeError((command, proc.stdout, proc.stderr))
    return elapsed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--legacy", type=Path, help="Trusted stage 1 Python script or bytecode")
    parser.add_argument("--runs", type=int, default=31)
    parser.add_argument("--output", type=Path, default=Path("reports/cli.json"))
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")
    meta = {"platform": platform.platform(), "runs": args.runs, "warmups": 3,
            "z3": subprocess.check_output(["z3", "-version"], text=True).strip(),
            "rust": subprocess.check_output(["rustc", "-V"], text=True).strip()}
    jobs = {}
    for profile in ["debug", "release"]:
        binary = f"target/{profile}/pyxiom"
        jobs[profile + "/version"] = ([binary, "--version"], "version", None)
        for name in ("correct", "branches"):
            jobs[f"{profile}/check/{name}"] = ([binary, "check", f"examples/{name}.py"], "CHECKED", None)
    for name, failure in CASES.items():
        commands = {p: [f"target/{p}/pyxiom"] for p in ["debug", "release"]}
        if args.legacy and name in ("correct", "rounding", "wrong_rate"):
            commands["python"] = [sys.executable, str(args.legacy)]
        for profile, command in commands.items():
            jobs[f"{profile}/prove/{name}"] = (command + ["prove", f"examples/{name}.py"],
                                              "DISPROVED" if failure else "PROVED", failure)
    if args.legacy:
        import z3
        meta.update(python=platform.python_version(), python_z3=z3.get_version_string(),
                    legacy_sha256=hashlib.sha256(args.legacy.read_bytes()).hexdigest())
    samples = {key: [] for key in jobs}
    rng = random.Random(42)
    keys = list(jobs)
    for i in range(-meta["warmups"], args.runs):
        rng.shuffle(keys)
        for key in keys:
            ms = run(*jobs[key])
            if i >= 0:
                samples[key].append(ms)
    if args.legacy:
        prove = runpy.run_path(str(args.legacy))["prove"]
        for name in ("correct", "rounding", "wrong_rate"):
            source = Path(f"examples/{name}.py").read_text()
            rows = []
            for i in range(-meta["warmups"], args.runs):
                start = time.perf_counter_ns()
                report = prove(source)
                elapsed = (time.perf_counter_ns() - start) / 1e6
                expected = "DISPROVED" if CASES[name] else "PROVED"
                if report["status"] != expected:
                    raise RuntimeError(report)
                if i >= 0:
                    rows.append(elapsed)
            samples[f"python/in_process/{name}"] = rows
    data = {"environment": meta, "milliseconds": samples}
    args.output.write_text(json.dumps(data, indent=2) + "\n")
    print("case  median_ms  p95_ms")
    for key, rows in sorted(samples.items()):
        print(key, round(statistics.median(rows), 3), round(sorted(rows)[math.ceil(.95*len(rows))-1], 3))


if __name__ == "__main__":
    main()
