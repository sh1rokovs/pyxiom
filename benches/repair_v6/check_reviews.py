"""Recompute every decision and verify the exact agent inputs without Codex."""

import json
import sys
import tempfile
from pathlib import Path
from experiment6 import base, freeze, inputs


def check(folder):
    recorded = json.loads((folder / "reviews.json").read_text())
    with tempfile.TemporaryDirectory() as temp:
        rebuilt = Path(temp)
        freeze(rebuilt)
        fresh = json.loads((rebuilt / "reviews.json").read_text())
        for k in base.CASES:
            for key in ("revision", "examples", "approved", "proposals", "sha256"):
                assert fresh[k][key] == recorded[k][key], (k, key)
            saved, prompt = inputs(folder, k, "saved")
            rules, request = inputs(folder, k, "rules")
            assert prompt == request
            assert (rules, request) == inputs(rebuilt, k, "rules")
            if recorded[k]["approved"]:
                selected = next(
                    p
                    for p in recorded[k]["proposals"]
                    if p["id"] == recorded[k]["approved"]
                )
                line = f"    #@ ensures {selected['id']}: {selected['condition']}\n".encode()
                assert rules["payments.py"].count(line) == 1
                rules["payments.py"] = rules["payments.py"].replace(line, b"")
            assert rules == saved, k
    questions = {k: p["disagreements"] for k, p in fresh.items() if p["disagreements"]}
    (folder / "disagreements.json").write_text(
        json.dumps(questions, ensure_ascii=False, indent=2) + "\n"
    )
    print("All proposals, decisions and trial inputs verified.")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
