"""Post-hoc check for this recorded run only. Never change submitted files."""

import json

from evaluate import ROOT, SPECS, candidate, points

folder = ROOT / "reports/repair_v3"
changes = {
    "03": ("version == 2 and amount < 5000", "version == 2"),
    "09-control": ("elif version == 2:", "if version == 2:"),
    "09-mcp": (
        "else:\n        if version == 2:\n            rounding = 50",
        "if version == 2:\n        rounding = 50",
    ),
    "11-mcp": ("elif version == 2:", "if version == 2:"),
    "12-control": ("version == 2 and amount <= 1000", "version == 2"),
    "12-mcp": ("version == 2 and block < 5", "version == 2"),
    "19": ("if amount >= 10:\n            rounding = 250", "rounding = 250"),
}
for row in json.loads((folder / "grades.json").read_text()):
    if row["functional"]:
        continue
    k = row["case"]
    tag = k + "-" + row["arm"]
    source = (folder / (tag + ".py")).read_text()
    before, after = changes.get(tag, changes.get(k))
    assert source.count(before) == 1
    spec = SPECS[k]
    original = candidate(source, spec)
    patched = candidate(source.replace(before, after), spec)
    corrected = 0
    for a, r in points(k):
        f = spec["oracle"](a, r)
        expected = a - f, f
        corrected += original["split_payment"](a, r) != expected
        assert patched["split_payment"](a, r) == expected
        assert patched["replay_payment"](a, r) == original["replay_payment"](a, r)
    assert corrected == row["failed_hidden"] > 0
    print(tag, corrected)
