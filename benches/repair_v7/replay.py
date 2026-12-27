"""Rebuild the trial HEAD and compare saved solutions offline."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from experiment7 import v6, inputs
from evaluate import candidate, SPECS


def replay(folder, k, arm):
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp)
        file = path / "payments.py"
        initial = inputs(folder, k, arm)[0]["payments.py"]
        file.write_bytes(initial)
        v6.base.git(path, "init", "-q")
        v6.base.git(path, "add", "payments.py")
        v6.base.git(path, "commit", "-qm", "Base")
        file.write_bytes((folder / arm / (k + ".py")).read_bytes())
        result = json.loads(
            subprocess.run(
                [v6.base.BIN, "compare", "payments.py"], cwd=temp, capture_output=True
            ).stdout
        )
        if result["status"] == "CHANGED":
            previous = candidate(initial.decode(), SPECS[k])
            current = candidate(file.read_text(), SPECS[k])
            for name, info in result["functions"].items():
                if info["status"] == "CHANGED":
                    point = info["input"]
                    args = (point["amount"], point["rate"])
                    assert list(previous[name](*args)) == info["original"], (
                        k,
                        arm,
                        info,
                    )
                    assert list(current[name](*args)) == info["current"], (k, arm, info)
                    info["cpython_replayed"] = True
        print(
            k,
            arm,
            result["status"],
            {n: v["status"] for n, v in result.get("functions", {}).items()},
            flush=True,
        )
        return result


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    results = {
        arm: {k: replay(folder, k, arm) for k in v6.base.CASES} for arm in sys.argv[2:]
    }
    if folder != v6.OLD and folder.resolve() != v6.OLD:
        (folder / "comparisons.json").write_text(json.dumps(results, indent=2) + "\n")
