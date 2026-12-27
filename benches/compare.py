"""Interleave two release binaries. Pass the pre-optimization binary as argv[1]."""
import argparse
import hashlib
import json
import random
from pathlib import Path

from cli import CASES, run


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("baseline", type=Path)
    parser.add_argument("--candidate", type=Path, default=Path("target/release/pyxiom"))
    args = parser.parse_args()
    binaries = {"before": args.baseline, "after": args.candidate}
    cases = {f"examples/{case}.py": failure for case, failure in CASES.items()}
    cases["benches/tiered.py"] = None
    samples = {case: {key: [] for key in binaries} for case in cases}
    rng = random.Random(42)
    for i in range(-3, 31):
        for case in rng.sample(list(cases), len(cases)):
            for key in rng.sample(list(binaries), 2):
                failure = cases[case]
                duration = run([binaries[key], "prove", case],
                               "DISPROVED" if failure else "PROVED", failure)
                if i >= 0:
                    samples[case][key].append(duration)
    hashes = {key: hashlib.sha256(path.read_bytes()).hexdigest() for key, path in binaries.items()}
    print(json.dumps({"sha256": hashes, "milliseconds": samples}, indent=2))


if __name__ == "__main__":
    main()
