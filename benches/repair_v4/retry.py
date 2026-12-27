"""Retry only capacity timeouts with no tool events, usage or source changes."""
import json
import shutil
import sys
from pathlib import Path

from experiment import ARMS, trial

root = Path(sys.argv[1])
for arm in ARMS:
    for file in sorted((root / arm).glob("??-*.json")):
        row = json.loads(file.read_text())
        if row["status"] != "timeout":
            continue
        key = row["case"]
        assert not row["events"] and row["usage"] is None
        assert row["source_sha256"] == row["final_sha256"]
        assert not (file.parent / f"{key}.jsonl").exists()
        assert "Selected model is at capacity" in (root / "run.log").read_text()
        archive = root / "infrastructure" / arm / key
        archive.mkdir(parents=True, exist_ok=False)
        for suffix in [".json", ".py"]:
            shutil.copy2(file.with_suffix(suffix), archive)
        trial(key, arm, root)
