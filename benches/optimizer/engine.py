"""Timed CLI comparisons on the same repair_v7 fixtures with 1 and 4 workers."""

import tempfile
import sys
import subprocess
from pathlib import Path
from time import perf_counter
from statistics import median
import json

from cases import OUT, ROOT

sys.path.insert(0, str(ROOT / "benches/repair_v7"))
from experiment7 import v6, inputs
from timing import measure

folder = ROOT / "reports/repair_v7"
measure(folder, OUT)
with tempfile.TemporaryDirectory() as work:
    root = Path(work)
    for k in v6.base.CASES:
        (root / f"{k}.py").write_bytes(inputs(folder, k, "git")[0]["payments.py"])
    v6.base.git(root, "init", "-q")
    v6.base.git(root, "add", ".")
    v6.base.git(root, "commit", "-qm", "Benchmark")
    for k in v6.base.CASES:
        (root / f"{k}.py").write_bytes((folder / f"git/{k}.py").read_bytes())
    times = {1: [], 4: []}
    for jobs in [1, 4, 4, 1] * 3:
        start = perf_counter()
        proc = subprocess.run(
            [v6.base.BIN, "compare", "--jobs", str(jobs)], capture_output=True, cwd=root
        )
        times[jobs].append((perf_counter() - start) * 1000)
        reports = json.loads(proc.stdout)["files"]
        assert len(reports) == 20
        for item in reports.values():
            assert (
                item["status"] == "CHANGED"
                and item["functions"]["replay_payment"]["status"] == "EQUIVALENT"
            )
    (OUT / "parallel.json").write_text(json.dumps(times, indent=2) + "\n")
    print({k: median(v) for k, v in times.items()})
