"""Use the same HTTP client, samples and round durations as the previous pilot."""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "accelerate"))
import load

if __name__ == "__main__":
    if len(sys.argv) not in (2, 3) or sys.argv[2:] not in ([], ["--auto"]):
        raise SystemExit("Pass a results directory containing plan.json")
    modes = ["original", "batch4", "rust", "totals", "batch", "totals4"]
    if sys.argv[2:]:
        modes = ["original", "auto", "rust", "loop", "batch", "totals"]
    asyncio.run(load.run(modes, shift=2))
