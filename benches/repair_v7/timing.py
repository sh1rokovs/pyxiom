"""Local component timings without model inference on the 20 submitted Git fixes."""

import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter

from experiment7 import inputs, v6


def measure(folder, output=None):
    rows = []
    for k in v6.base.CASES:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            file = path / "payments.py"
            file.write_bytes(inputs(folder, k, "git")[0]["payments.py"])
            v6.base.git(path, "init", "-q")
            v6.base.git(path, "add", "payments.py")
            v6.base.git(path, "commit", "-qm", "Base")
            file.write_bytes((folder / "git" / (k + ".py")).read_bytes())
            with subprocess.Popen(
                [v6.base.BIN, "mcp", "--root", temp],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
            ) as proc:

                def send(method, params, seq=None):
                    req = dict(jsonrpc="2.0", method=method, params=params)
                    if seq is not None:
                        req["id"] = seq
                    proc.stdin.write(json.dumps(req) + "\n")
                    proc.stdin.flush()
                    if seq is not None:
                        return json.loads(proc.stdout.readline())["result"]

                send(
                    "initialize",
                    {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {},
                        "clientInfo": {"name": "timing", "version": "1"},
                    },
                    1,
                )
                send("notifications/initialized", {})
                for i, tool in enumerate(["verify_changes", "compare_behavior"] * 4, 2):
                    start = perf_counter()
                    out = send(
                        "tools/call",
                        dict(name=tool, arguments={"file": "payments.py"}),
                        i,
                    )
                    ms = round((perf_counter() - start) * 1000, 3)
                    result = json.loads(out["content"][0]["text"])
                    rows.append(
                        dict(
                            case=k,
                            tool=tool,
                            first=i < 4,
                            ms=ms,
                            status=result["status"],
                        )
                    )
                proc.stdin.close()
    ((output or folder) / "timing.json").write_text(json.dumps(rows, indent=2) + "\n")
    for tool in ["verify_changes", "compare_behavior"]:
        for first in [True, False]:
            times = sorted(
                r["ms"] for r in rows if r["first"] == first and r["tool"] == tool
            )
            print(
                tool,
                first,
                "p50",
                median(times),
                "p95",
                times[95 * len(times) // 100 - 1],
            )


if __name__ == "__main__":
    measure(Path(sys.argv[1]),Path(sys.argv[2]) if len(sys.argv)>2 else None)
