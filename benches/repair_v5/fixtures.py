"""Freeze the previous experiment's answers. No hidden formula is used here."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent / "repair_v3"))
from trials import base

ARMS = ("control", "text", "saved")
TEST = "test_pyxiom_payments_split_payment.py"


def fixture_dir(folder):
    """Tracked datasets live with tests. New experiment outputs stay self-contained."""
    folder = folder.resolve()
    if folder.parent == ROOT / "reports" and folder.name in {"repair_v5", "repair_v6", "repair_v7"}:
        return ROOT / "tests" / "fixtures" / "repair"
    return folder / "fixtures"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def freeze(dest):
    manifest = {}
    for k in base.CASES:
        source = (base.HERE / "cases" / f"{k}.py").read_bytes()
        answers = {}
        log = ROOT / "reports/repair_v4/answered" / f"{k}.jsonl"
        for event in map(json.loads, log.read_text().splitlines()):
            for q in event["questions"]:
                if "simulated_answer" in q:
                    inp = q["input"]
                    point = inp["amount"], inp["rate"]
                    value = {"input": inp, "answer": q["simulated_answer"]}
                    assert answers.setdefault(point, value) == value
        folder = dest / "fixtures" / k
        folder.mkdir(parents=True, exist_ok=False)
        file = folder / "payments.py"
        file.write_bytes(source)
        batch = folder / "answers.json"
        batch.write_text(json.dumps(list(answers.values()), indent=2) + "\n")
        if answers:
            cmd = [base.BIN, "record", file, "--answers", batch, "--write"]
            result = json.loads(subprocess.check_output(cmd))
            assert result["added"] == len(answers)
            assert json.loads(subprocess.check_output(cmd))["added"] == 0
        manifest[k] = {
            "count": len(answers),
            "original": digest(source),
            "log": digest(log.read_bytes()),
            "files": {f.name: digest(f.read_bytes()) for f in folder.iterdir()},
        }
    assert sum(v["count"] for v in manifest.values()) == 71
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    freeze(Path(sys.argv[1]))
