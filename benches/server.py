"""Run from project root after cargo build --release. JSON results go to stdout."""
import argparse
import json
import random
import subprocess
import tempfile
import time
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def server(binary):
    with subprocess.Popen([binary, "serve"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True) as process:
        try:
            yield process
        finally:
            process.stdin.close()
            process.wait(timeout=5)


def exchange(process, payload):
    process.stdin.write(payload + "\n")
    process.stdin.flush()
    response = process.stdout.readline()
    if not response:
        raise RuntimeError(f"server stopped with {process.poll()}")
    return response


def elapsed(start):
    return (time.perf_counter_ns() - start) / 1e6


def checked(response):
    report = json.loads(response)
    if report["status"] != "PROVED":
        raise RuntimeError(report)
    return report


def single(binary, baseline, example, samples, rng):
    file = f"examples/{example}.py"
    payload = json.dumps(dict(method="prove", file=file))
    forced = json.dumps(dict(method="prove", file=file, full=True))
    with server(binary) as warm:
        checked(exchange(warm, payload))
        modes = ["cold", "full", "hit", "cli"] + (["previous_cli"] if baseline else [])
        for i in range(-3, 31):
            for mode in rng.sample(modes, len(modes)):
                start = time.perf_counter_ns()
                if mode == "cold":
                    with server(binary) as child:
                        result = exchange(child, payload)
                        duration = elapsed(start)
                elif mode in ("cli", "previous_cli"):
                    command = binary if mode == "cli" else baseline
                    result = subprocess.check_output([command, "prove", file])
                    duration = elapsed(start)
                else:
                    result = exchange(warm, forced if mode == "full" else payload)
                    duration = elapsed(start)
                report = checked(result)
                if report.get("cache_hit", False) != (mode == "hit"):
                    raise RuntimeError((mode, report))
                if i >= 0:
                    samples[f"{example}/{mode}"].append(duration)


def fixture():
    source = Path("examples/branches.py").read_text()
    other = Path("examples/correct.py").read_text()
    partner = source[source.index("def split_payment"):].replace("split_payment", "partner")
    return "\n\n".join([source, partner, *(other.replace("split_payment", f"store_{i}") for i in range(6))])


def batch(binary, path, samples, rng):
    source = fixture()
    variants = {
        "unchanged": (source, set()),
        "one": (source.replace("return amount - platform, platform",
                               "return amount - platform + 0, platform", 1), {"split_payment"}),
        "shared": (source.replace("return total * percent", "return (total + 0) * percent"),
                   {"split_payment", "partner"}),
    }
    for name, (other, changed) in variants.items():
        with server(binary) as incremental, server(binary) as full:
            jobs = {"incremental": incremental, "full": full}
            payloads = {key: json.dumps(dict(method="verify_changes", file=str(path),
                                             full=key=="full")) for key in jobs}
            for i in range(-3, 31):
                path.write_text(other if i % 2 else source)
                answers = {}
                for key in rng.sample(list(jobs), 2):
                    start = time.perf_counter_ns()
                    response = exchange(jobs[key], payloads[key])
                    duration = elapsed(start)
                    result = checked(response)
                    reports = result["reports"]
                    expected = set(reports) if key == "full" or i == -3 else changed
                    if len(reports) != 8 or set(result["checked"]) != expected:
                        raise RuntimeError((key, name, i, result))
                    for entry in reports.values():
                        entry.pop("cache_hit")
                    answers[key] = reports
                    if i >= 0:
                        samples[f"batch/{name}/{key}"].append(duration)
                if answers["full"] != answers["incremental"]:
                    raise RuntimeError((name, i, answers))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", default="target/release/pyxiom")
    parser.add_argument("--baseline")
    args = parser.parse_args()
    rng = random.Random(42)
    samples = defaultdict(list)
    for example in ("correct", "branches"):
        single(args.binary, args.baseline, example, samples, rng)
    with tempfile.TemporaryDirectory() as temp:
        batch(args.binary, Path(temp) / "payments.py", samples, rng)
    print(json.dumps({"warmups": 3, "runs": 31, "milliseconds": samples}, indent=2))


if __name__ == "__main__":
    main()
