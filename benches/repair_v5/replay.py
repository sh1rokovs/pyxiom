"""Replay earlier implementations and inject one-cent errors outside paid sessions."""

import ast
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "repair_v3"))
from evaluate import SPECS, candidate
from fixtures import fixture_dir, ROOT, TEST, base


def proof(path):
    proc = subprocess.run(
        [base.BIN, "prove", path, "--timeout-ms", "15000"],
        capture_output=True,
        check=False,
    )
    return json.loads(proc.stdout)


def exercise(folder, k, arm):
    filename = "control" if arm == "control" else "mcp"
    source = (ROOT / "reports/repair_v4" / arm / f"{k}-{filename}.py").read_text()
    candidate(source, SPECS[k])
    answers = fixture_dir(folder) / k / "answers.json"
    items = json.loads(answers.read_text())
    if not items:
        return None
    with TemporaryDirectory() as td:
        work = Path(td)
        path = work / "payments.py"
        path.write_text(source)
        before = proof(path)
        assert before["status"] == "PROVED"
        result = json.loads(
            subprocess.check_output(
                [base.BIN, "record", path, "--answers", answers, "--write"]
            )
        )
        assert result["added"] == len(items)
        assert (work / TEST).read_bytes() == (
            fixture_dir(folder) / k / TEST
        ).read_bytes()
        original = path.read_text()

        def check():
            data = proof(path)
            props = {
                key
                for key, p in data["properties"].items()
                if p["status"] == "DISPROVED" and key.startswith("pyxiom_answer_")
            }
            test = subprocess.run(
                [sys.executable, "-B", "-m", "unittest", "-q", TEST],
                cwd=work,
                capture_output=True,
                text=True,
                check=False,
            )
            assert f"Ran {len(items)} test" in test.stderr, test.stderr
            failed = {
                line.split()[1].removeprefix("test_")
                for line in test.stderr.splitlines()
                if line.startswith("FAIL: test_pyxiom_answer_")
            }
            assert failed == props and bool(test.returncode) == bool(props), (
                k,
                arm,
                props,
                test.stderr,
            )
            assert data["status"] == ("DISPROVED" if props else "PROVED")
            return sorted(props)

        detected = check()
        synthetic = []
        if arm == "answered":
            assert not detected
            # One injected early return per confirmed input, preserving the total.
            split = next(
                n for n in ast.parse(original).body if n.name == "split_payment"
            )
            lines = original.splitlines(keepends=True)
            changes = []
            for item in items:
                a, r = item["input"]["amount"], item["input"]["rate"]
                x, y = item["answer"]
                changes.append(
                    f"    if amount == {a} and rate == {r}:\n        return {x - 1}, {y + 1}\n"
                )
            lines.insert(split.body[0].lineno - 1, "".join(changes))
            path.write_text("".join(lines))
            synthetic = check()
            assert len(synthetic) == len(items)
        return {
            "examples": len(items),
            "previous_failures": detected,
            "injected_detected": synthetic,
        }


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    rows = {}
    for k in SPECS:
        rows[k] = {arm: exercise(folder, k, arm) for arm in ["control", "answered"]}
        if rows[k]["control"]:
            print(
                k,
                len(rows[k]["control"]["previous_failures"]),
                len(rows[k]["answered"]["injected_detected"]),
                flush=True,
            )
    (folder / "replay.json").write_text(json.dumps(rows, indent=2) + "\n")
