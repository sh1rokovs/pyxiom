"""Run 20 paired Codex trials. Uses the same CLI protocol as the first experiment."""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "repair"))
import run as base

base.HERE = HERE
base.CASES = json.loads((HERE / "cases.json").read_text())
base.EXTRA = (
    "Также вызови MCP pyxiom.verify_changes и pyxiom.test_contracts с file=payments.py "
    "для итоговой правки и учти результаты. Выживший мутант сам по себе не ошибка."
)


def pair(key):
    arms = ["control", "mcp"]
    if int(key) % 2 == 0:
        arms.reverse()
    for arm in arms:
        base.trial(key, arm, args.out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if list(args.out.glob("*.json")):
        parser.error("Choose a fresh output directory")
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(pair, base.CASES))
