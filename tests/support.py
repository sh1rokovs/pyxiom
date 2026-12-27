import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Build extensions with the interpreter that will import them.
os.environ.setdefault("PYXIOM_PYTHON", sys.executable)
CLI = ROOT / "target/debug/pyxiom"
NATIVE_MODULE = "pyxiom_native.pyd" if sys.platform == "win32" else "pyxiom_native.so"
CORRECT = (ROOT / "examples/correct.py").read_text()


BRANCHES = (ROOT / "examples/branches.py").read_text()


def create_test_link(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target)
    except OSError as error:
        if getattr(error, "winerror", None) == 1314:
            raise unittest.SkipTest("Windows requires permission to create symlinks") from error
        raise


def prove(source: str, timeout_ms: int = 5000) -> dict:
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "payment.py"
        path.write_text(source)
        proc = subprocess.run(
            [CLI, "prove", path, "--timeout-ms", str(timeout_ms)], capture_output=True
        )
        return json.loads(proc.stdout)


def answer(a: int, r: int, fee: int | float) -> dict[str, object]:
    return {"input": {"amount": a, "rate": r}, "answer": [a - fee, fee]}
