"""After grading, verify one local repair per residual defect in this run."""

from measure import ARMS, HERE, SPECS, candidate, filenames, points, read

folder = HERE.parents[1] / "reports/repair_v4"
changes = {
    "03": ("version == 2 and amount < 5000", "version == 2"),
    "09-control": (
        "else:\n        if version == 2:\n            rounding = 50",
        "if version == 2:\n        rounding = 50",
    ),
    "09-questions": ("elif version == 2:", "if version == 2:"),
    "12": ("version == 2 and block < 5", "version == 2"),
    "19": ("if amount >= 10:\n            rounding = 250", "rounding = 250"),
}

for triple in read(folder / "grades.json"):
    for arm in ARMS:
        row = triple[arm]
        if row["functional"]:
            continue
        k = row["case"]
        source = (folder / arm / (filenames(k, arm) + ".py")).read_text()
        before, after = changes.get(k + "-" + arm, changes.get(k))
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
        print(k, arm, corrected)
