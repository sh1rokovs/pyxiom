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
base.PROMPT = """Исправь расчёт split_payment в payments.py по заявке и всем контрактам #@. Заявка неполная. {rule}
Сохрани прежние результаты архивного replay_payment и все правила вне изменений. Денежные суммы целочисленные, в копейках. Работай только с payments.py и test_public.py в текущем каталоге. Меняй только тела функций в payments.py, сохрани сигнатуры, директивы и их смысл. Используй простые присваивания, целочисленную арифметику, if и return. Проверь через python3.12 -m unittest -q. {extra}
Не обращайся к внешним источникам. В конце кратко опиши исправление."""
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
