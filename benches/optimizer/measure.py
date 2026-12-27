"""Fresh CPython process per native module. Measure calls including Python ABI."""

import json, shutil, sys, tempfile, subprocess, time, tracemalloc
from pathlib import Path
from statistics import median
from cases import ROOT, OUT

sys.path.insert(0, str(ROOT / "src"))
from optimizer import load, candidates

CLI = ROOT / "target/release/pyxiom"
LABELS = ("original", "control", "optimized", "rust")


def invoke(*args, cwd=None):
    p = subprocess.run([CLI, *args], cwd=cwd, capture_output=True)
    result = json.loads(p.stdout)
    if p.returncode == 2:
        raise ValueError(result)
    return result


def measure(k, dest):
    case = k + ".py"
    original = OUT / "original" / case
    other = OUT / "control" / case
    trial = json.loads(other.with_suffix(".json").read_text())
    assert trial["status"] == "completed"
    row = {
        "case": k,
        "codex_seconds": trial["seconds"],
        "tokens": trial["usage"]["input_tokens"] + trial["usage"]["output_tokens"],
    }
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        src = work / "payments.py"
        shutil.copyfile(original, src)
        for args in (["init", "-q"], ["add", src.name], ["commit", "-qm", "original"]):
            subprocess.run(
                [
                    "git",
                    "-c",
                    "user.name=Benchmark",
                    "-c",
                    "user.email=test@example.invalid",
                    "-c",
                    "commit.gpgsign=false",
                    "-c",
                    "core.hooksPath=/dev/null",
                    *args,
                ],
                cwd=work,
                check=True,
            )
        start = time.perf_counter()
        plan = invoke("optimize", src)
        row["optimization_seconds"] = time.perf_counter() - start
        row["plan"] = plan
        if plan["status"] == "REVIEW_REQUIRED":
            # Apply the exact preview to a disposable copy only; no second timing
            # gate that would bias the independent holdout measurements.
            opt = next(
                c["source"]
                for c in candidates(original.read_text(), "split_payment")["items"]
                if c["diff"] == plan["diff"]
            )
            src.write_text(opt)
        shutil.copyfile(src, dest / case)
        row["pyxiom_proof"] = invoke("compare", src.name, cwd=work)["status"]
        assert row["pyxiom_proof"] == "EQUIVALENT"
        shutil.copyfile(other, src)
        row["codex_proof"] = invoke("compare", src.name, cwd=work)["status"]
        start = time.perf_counter()
        invoke("native", original, "--out", work / "build")
        row["build_seconds"] = time.perf_counter() - start
        sys.path.insert(0, str(work / "build"))
        import pyxiom_native

        fns = [
            load(p.read_text(), "split_payment") for p in (original, other, dest / case)
        ]
        fns.append(pyxiom_native.split_payment)
        row["fallback_calls"] = 0

        def fallback(a, r):
            row["fallback_calls"] += 1
            return fns[0](a, r)

        pyxiom_native.fallback = fallback
        points = [
            (a, r)
            for a in (*range(1, 201), 499, 500, 999, 1000, 1001, 10**9, 2**63 - 1)
            for r in range(101)
        ]
        row["points"] = len(points)
        row["errors"] = {
            label: sum(fn(a, r) != fns[0](a, r) for a, r in points)
            for label, fn in zip(LABELS, fns)
        }
        pyxiom_native.fallback = fns[0]
        for a in [2**63, 10**100, 10**500]:
            for r in (0, 1, 50, 100):
                assert pyxiom_native.split_payment(a, r) == fns[0](a, r)
        # Independent, fixed timing distribution, outside the selection sample.
        cases = [(1 + (i * 104729) % 1_000_003, (i * 37) % 101) for i in range(256)]

        def run(fn):
            start = time.perf_counter_ns()
            for _ in range(250):
                for a, r in cases:
                    fn(a, r)
            return (time.perf_counter_ns() - start) / 64000

        times = {l: [] for l in LABELS}
        for fn in fns:
            run(fn)
        for i in range(12):
            for j in range(4):
                ix = (j + i) % 4
                times[LABELS[ix]].append(run(fns[ix]))
        row["ns"] = {l: median(v) for l, v in times.items()}
        row["peak_python_bytes"] = {}
        for l, fn in zip(LABELS, fns):
            tracemalloc.start()
            for a, r in cases:
                fn(a, r)
            row["peak_python_bytes"][l] = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
    return row


def run(dest):
    dest.mkdir(exist_ok=True)
    rows = []
    for i in range(1, 21):
        k = f"{i:02d}"
        out = subprocess.check_output([sys.executable, __file__, k, str(dest)])
        row = json.loads(out)
        (dest / (k + ".json")).write_text(json.dumps(row, indent=2) + "\n")
        rows.append(row)
        print(k, row["codex_proof"], row["plan"]["status"], row["ns"], flush=True)
    (dest.parent / "measurements.json").write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    if len(sys.argv) == 3:
        print(json.dumps(measure(sys.argv[1], Path(sys.argv[2]))))
    else:
        run(OUT / "optimized")
