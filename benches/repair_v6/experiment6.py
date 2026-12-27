"""Freeze developer-reviewed rules, then run the v5 trial protocol."""

import ast
import itertools
import json
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "repair_v5"))
import experiment as prev
from fixtures import fixture_dir, ROOT, base, digest

OLD = ROOT / "reports/repair_v5"
ARMS = ("control", "saved", "rules")
ORDERS = list(itertools.permutations(ARMS))
original = prev.inputs


def inputs(dest, k, arm):
    files, prompt = original(dest, k, "saved" if arm == "rules" else arm)
    if arm == "rules":
        data = (dest / "rules_input" / k / "payments.py").read_bytes()
        assert (
            digest(data) == json.loads((dest / "reviews.json").read_text())[k]["sha256"]
        )
        files["payments.py"] = data
    return files, prompt


def review(rule, oracle):
    tree = ast.parse(rule["fee"], mode="eval")
    for node in ast.walk(tree):
        if type(node) not in (
            ast.Expression,
            ast.BinOp,
            ast.UnaryOp,
            ast.Add,
            ast.Sub,
            ast.Mult,
            ast.FloorDiv,
            ast.USub,
            ast.Name,
            ast.Constant,
            ast.Load,
        ):
            raise ValueError(node)
    code = compile(tree, "<fee>", "eval")
    lo, hi = rule["range"]["amount"]
    low, high = rule["range"]["rate"]
    for a in range(lo, hi + 1):
        for r in range(low, high + 1):
            fee = eval(code, {"__builtins__": {}}, {"amount": a, "rate": r})
            expected = oracle(a, r)
            if fee != expected:
                return [a, r, fee, expected]
    return None


def freeze(dest):
    from design import SPECS

    shutil.copytree(fixture_dir(OLD), dest / "fixtures")
    shutil.copyfile(OLD / "manifest.json", dest / "manifest.json")
    reviews = {}
    for k in base.CASES:
        data = original(dest, k, "saved")[0]["payments.py"]
        file = dest / "rules_input" / k / "payments.py"
        file.parent.mkdir(parents=True)
        file.write_bytes(data)
        cmd = [base.BIN, "generalize", file]
        start = time.monotonic()
        plan = json.loads(subprocess.check_output(cmd))
        assert plan["revision"] == digest(data)
        accepted = []
        for rule in plan["proposals"]:
            rule["counterexample"] = review(rule, SPECS[k]["oracle"])
            if rule["counterexample"] is None:
                accepted.append(rule)
        plan["approved"] = None
        if accepted:
            chosen = max(accepted, key=lambda x: (len(x["support"]), x["new_inputs"]))
            plan["approved"] = chosen["id"]
            result = json.loads(
                subprocess.check_output(
                    cmd
                    + [
                        "--approve",
                        chosen["id"],
                        "--revision",
                        plan["revision"],
                        "--write",
                    ]
                )
            )
            assert result["status"] == "RECORDED"
        plan["seconds"] = round(time.monotonic() - start, 4)
        plan["sha256"] = digest(file.read_bytes())
        reviews[k] = plan
        print(
            k,
            len(plan["proposals"]),
            len(accepted),
            chosen["new_inputs"] if accepted else 0,
            flush=True,
        )
    (dest / "reviews.json").write_text(
        json.dumps(reviews, indent=2, ensure_ascii=False) + "\n"
    )


def run(dest):
    prev.inputs = inputs

    def triple(k):
        for arm in ORDERS[(int(k) - 1) % 6]:
            prev.trial(dest, k, arm)

    for arm in ARMS:
        (dest / arm).mkdir()
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(triple, base.CASES))


if __name__ == "__main__":
    {"freeze": freeze, "run": run}[sys.argv[1]](Path(sys.argv[2]).resolve())
