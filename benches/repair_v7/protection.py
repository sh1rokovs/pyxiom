"""Independent, deliberately targeted changes on the previous fixed programs."""

import ast
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from collections import Counter

from experiment7 import v6, OLD
from evaluate import audit


def edits(source):
    name = "replay_payment"
    start = next(f for f in ast.parse(source).body if f.name == name).body[0].lineno - 1
    lines = source.splitlines(keepends=True)
    head, body = "".join(lines[:start]), "".join(lines[start:])
    exact = "    #@ ensures conservation: result[0] + result[1] == amount\n"
    assert head.endswith(exact)
    yield "removed", head.removesuffix(exact) + body
    yield "weakened", head.removesuffix(exact) + exact.replace("==", "<=") + body
    yield "narrowed", head + "    #@ requires amount != 101\n" + body
    yield (
        "equivalent_contract",
        head.removesuffix(exact)
        + exact.replace(
            "result[0] + result[1] == amount", "amount - result[0] == result[1]"
        )
        + body,
    )
    yield "equivalent_code", head + "    rate = rate + 0\n" + body
    # At this input every original archived fee is nonnegative.
    yield (
        "archive",
        head + "    if amount == 101 and rate == 0:\n        return 102, -1\n" + body,
    )


def measure(dest):
    rows = []
    for k in v6.base.CASES:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            file = path / "payments.py"
            source = (OLD / "rules" / (k + ".py")).read_text()
            file.write_text(source)
            v6.base.git(path, "init", "-q")
            v6.base.git(path, "add", "payments.py")
            v6.base.git(path, "commit", "-qm", "Reference")
            for kind, text in edits(source):
                file.write_text(text)
                proof = audit(file, "replay_payment")
                diff = json.loads(
                    subprocess.run(
                        [v6.base.BIN, "compare", "payments.py"],
                        cwd=path,
                        capture_output=True,
                    ).stdout
                )
                entry = diff["functions"]["replay_payment"]
                rows.append(
                    dict(
                        case=k,
                        kind=kind,
                        proof=proof,
                        comparison=diff["status"],
                        changes=diff["contracts"],
                        archive=entry,
                    )
                )
    (dest / "sensitivity.json").write_text(json.dumps(rows, indent=2) + "\n")
    print(Counter((r["kind"], r["proof"], r["comparison"]) for r in rows))


if __name__ == "__main__":
    measure(Path(sys.argv[1]))
