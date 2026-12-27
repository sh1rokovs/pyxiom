"""Require proofs as well as behavioural equivalence for the positive fixtures."""

import json
import os
import subprocess
import sys
from pathlib import Path

DEBUG = Path(__file__).resolve().parents[2] / "target/debug"
CLI = DEBUG / ("pyxiom.exe" if os.name == "nt" else "pyxiom")
OUTPUT = Path("target/contracts")
REQUIRED = {"seller_nonnegative", "platform_nonnegative", "conservation", "fee"}
TARGETS = ("examples/correct.py", "examples/branches.py")


def baseline() -> str:
    if base := os.getenv("PR_BASE"):
        return base
    previous = os.getenv("PREVIOUS")
    if os.getenv("GITHUB_REF") == "refs/heads/main" and previous and previous != "0" * 40:
        return previous
    return subprocess.check_output(["git", "merge-base", "origin/main", "HEAD"], text=True).strip()


def main(base: str) -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    print(f"Baseline: {base}")
    errors = []
    for path in TARGETS:
        for action, args in (
            ("prove", ["--function", "split_payment"]),
            ("compare", ["--base", base]),
        ):
            proc = subprocess.run(
                [CLI, action, path, *args, "--format", "json"], stdout=subprocess.PIPE
            )
            (OUTPUT / f"{Path(path).stem}-{action}.json").write_bytes(proc.stdout)
            report = json.loads(proc.stdout)
            status = report["status"]
            print(path, action, status)
            if action == "prove":
                properties = report.get("properties", {})
                ok = status == "PROVED" and all(
                    properties.get(key, {}).get("status") == "PROVED" for key in REQUIRED
                )
            else:
                ok = status == "EQUIVALENT"
            if proc.returncode or not ok:
                reason = "missing required proof" if status == "PROVED" else status
                errors.append(f"{path} {action}: {reason}")
    if errors:
        raise SystemExit("\n".join(errors))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else baseline())
