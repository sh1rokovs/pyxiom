"""Exercise each transition on the disposable benchmark copy before HTTP load."""

import json
import sys
import time
from pathlib import Path

out = Path(sys.argv[1])
sys.path.insert(0, str(out / "service"))
from settlement import settle_rows

rows = json.loads((out / "inputs.json").read_text()) * 16
expected = settle_rows.__wrapped__(rows)
history = []
for percent in (0, 1, 10, 50):
    start = time.perf_counter_ns()
    for calls in range(1, 50001):
        if settle_rows(rows) != expected:
            raise ValueError("Incorrect result")
        state = settle_rows.pyxiom_rollout()
        if state["reason"]:
            raise RuntimeError(state)
        if state["stage"] != percent:
            break
    else:
        raise TimeoutError("No progression")
    counts = next(r for r in state["stages"] if r["stage"] == percent)
    history.append(
        dict(
            **counts,
            next=state["stage"],
            duration_ms=(time.perf_counter_ns() - start) / 1e6,
        )
    )
    print(history[-1], flush=True)
(out / "ramp.json").write_text(json.dumps(history, indent=2) + "\n")
