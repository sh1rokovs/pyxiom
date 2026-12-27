"""60 paid Codex sessions in counterbalanced triples. Reuse the frozen repair_v3 inputs."""
import argparse
import importlib.util
import itertools
import json
import shlex
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"repair_v3"))
from trials import base

ARMS=("control","questions","answered")
ORDERS=list(itertools.permutations(ARMS))
EXTRA="""Также вызови MCP pyxiom.verify_changes и pyxiom.clarify_requirements с file=payments.py после исправления, учти результаты и перепроверь итоговую версию. Вопрос сам по себе не доказывает ошибку. Если есть simulated_answer, это уточнение для конкретного входа в формате [выплата, комиссия]. Выведи общее правило без подгонки под примеры. Если ответов нет, отметь существенные неясности в конце, не ожидая ответа."""


def trial(k,arm,out):
    # Each worker owns its runner configuration. No global cwd/config changes.
    spec=importlib.util.spec_from_file_location("runner",base.__file__)
    runner=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    runner.HERE,runner.CASES,runner.PROMPT=base.HERE,base.CASES,base.PROMPT
    runner.EXTRA=EXTRA
    folder=out/arm
    tag="control" if arm=="control" else "mcp"
    with tempfile.TemporaryDirectory(dir="/private/tmp",prefix="pyxiom-trial-") as tmp:
        log=Path(tmp)/"questions.jsonl"
        if tag=="mcp":
            runner.BIN=Path(tmp)/"adapter"
            cmd=shlex.join([sys.executable,str(HERE/"bridge.py"),k,arm,str(log)])
            runner.BIN.write_text('#!/bin/sh\nexec '+cmd+' "$@"\n')
            runner.BIN.chmod(0o700)
        print("START",k,arm,flush=True)
        try:
            runner.trial(k,tag,folder)
        finally:
            if log.exists():
                (folder/f"{k}.jsonl").write_bytes(log.read_bytes())


def triple(k):
    for arm in ORDERS[(int(k)-1)%6]:
        trial(k,arm,args.out)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    for arm in ARMS:
        (args.out/arm).mkdir(parents=True,exist_ok=False)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(triple,base.CASES))
