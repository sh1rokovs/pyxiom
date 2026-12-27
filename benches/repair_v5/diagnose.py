"""Post-hoc local repairs for this run only. No submission files are edited."""

from fixtures import ROOT
from score import SPECS, candidate, points, read

folder = ROOT / "reports/repair_v5"
edits = {
    "03": ("version == 2 and amount < 5000", "version == 2"),
    "09": (
        "else:\n        if version == 2:\n            rounding = 50",
        "if version == 2:\n        rounding = 50",
    ),
    "12": ("version == 2 and block < 5", "version == 2"),
    "19": ("version == 2 and amount >= 10", "version == 2"),
}

for row in read(folder / "grades.json"):
    if row["functional"]:
        continue
    k = row["case"]
    arm = row["arm"]
    source = (folder / arm / f"{k}.py").read_text()
    old, new = edits[k]
    assert source.count(old) == 1, (k, arm)
    spec = SPECS[k]
    original = candidate(source, spec)
    patched = candidate(source.replace(old, new), spec)
    corrected = 0
    for a, r in points(k):
        fee = spec["oracle"](a, r)
        expected = a - fee, fee
        corrected += original["split_payment"](a, r) != expected
        assert patched["split_payment"](a, r) == expected
        assert patched["replay_payment"](a, r) == original["replay_payment"](a, r)
    assert corrected == row["failed_hidden"] > 0
    print(k, arm, corrected)
