"""Single-input regressions on the same known-good implementations."""

import ast
import json
import sys
import tempfile
from pathlib import Path
from experiment6 import ROOT, inputs
from evaluate import audit, SPECS


def bounds(rule):
    l, h = rule["range"]["amount"]
    u, v = rule["range"]["rate"]
    return {(a, r) for a in range(l, h + 1) for r in range(u, v + 1)}


def selected(plan):
    return next((p for p in plan["proposals"] if p["id"] == plan["approved"]), None)


def measure(folder):
    plans = json.loads((folder / "reviews.json").read_text())
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / "payments.py"
        for k, plan in plans.items():
            rule = selected(plan)
            if not rule:
                continue
            source = (ROOT / f"reports/repair_v4/answered/{k}-mcp.py").read_text()
            entry = next(
                fn for fn in ast.parse(source).body if fn.name == "split_payment"
            )
            pos = entry.body[0].lineno - 1
            lines = source.splitlines(keepends=True)
            a, r, f = rule["example"]
            assert f == SPECS[k]["oracle"](a, r)
            assert (a, r) not in {(x, y) for x, y, _ in rule["support"]}
            for delta in (0, -1, 1):
                row = dict(case=k, point=[a, r], fee=f, delta=delta)
                mutation = (
                    f"    if amount == {a} and rate == {r}:\n        return {a - f - delta}, {f + delta}\n"
                    if delta
                    else ""
                )
                for arm in ("saved", "rules"):
                    data = inputs(folder, k, arm)[0]["payments.py"].decode()
                    extra = [
                        s for s in data.splitlines(True) if "#@ ensures pyxiom_" in s
                    ]
                    file.write_text(
                        "".join(lines[:pos] + extra + [mutation] + lines[pos:])
                    )
                    row[arm] = audit(file, "split_payment")
                print(row, flush=True)
                rows.append(row)
    (folder / "sensitivity.json").write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    measure(Path(sys.argv[1]))
