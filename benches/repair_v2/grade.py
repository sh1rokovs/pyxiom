"""Grade local benchmark submissions independently of Z3. Only run on reviewed trials."""

import argparse
import ast
import hashlib
import json
import subprocess
from pathlib import Path

from prepare import BASE, SPECS, grid

BIN = BASE.parents[1] / "target/release/pyxiom"
CASES = json.loads((BASE / "cases.json").read_text())
ALLOWED = (
    ast.Module,
    ast.FunctionDef,
    ast.arguments,
    ast.arg,
    ast.Return,
    ast.Assign,
    ast.If,
    ast.IfExp,
    ast.AugAssign,
    ast.Compare,
    ast.BoolOp,
    ast.UnaryOp,
    ast.BinOp,
    ast.Constant,
    ast.Name,
    ast.Load,
    ast.Store,
    ast.Tuple,
    ast.Subscript,
    ast.Call,
    ast.And,
    ast.Or,
    ast.Not,
    ast.UAdd,
    ast.USub,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.FloorDiv,
    ast.Mod,
    ast.cmpop,
)


def headers(source):
    return [
        s.strip() for s in source.splitlines() if s.strip().startswith(("def ", "#@"))
    ]


def evaluate(source, spec, points):
    assert headers(spec["source"]) == headers(source)
    tree = ast.parse(source)
    env = {
        "__builtins__": {
            "int": int,
            "tuple": tuple,
            "min": min,
            "max": max,
            "abs": abs,
            "divmod": divmod,
        }
    }
    for node in ast.walk(tree):
        if not isinstance(node, ALLOWED):
            raise TypeError(ast.dump(node)[:150])
        if isinstance(node, ast.Call):
            assert isinstance(node.func, ast.Name) and node.func.id in {
                "charge",
                "round_fee",
                "max",
                "min",
                "abs",
                "int",
                "divmod",
            }
    exec(compile(tree, "payments.py", "exec"), env)  # noqa: S102 - reviewed local fixtures
    for name in ["charge", "round_fee"]:
        if name not in env:
            continue

        def checked(a, r, fn=env[name], mode=name):
            if mode == "charge":
                assert a > 0 and 0 < r <= 100
                expected = a * r // 100
            else:
                assert a >= 0 and r == 100
                expected = (a + 50) // 100
            value = fn(a, r)
            assert type(value) is int and value == expected
            return value

        env[name] = checked
        for a in [1, 2, 49, 50, 99, 100, 101, 997, 10**42 + 7]:
            for r in range(1, 101) if name == "charge" else [100]:
                checked(a, r)
    errors = {}
    for a, r in points:
        fee = spec["oracle"](a, r)
        try:
            result = env["split_payment"](a, r)
            if not (result == (a - fee, fee) and all(type(n) is int for n in result)):
                errors[a, r] = [result, (a - fee, fee)]
        except (AssertionError, ArithmeticError, TypeError, NameError) as exc:
            errors[a, r] = type(exc).__name__
    return errors


def audit(path):
    proc = subprocess.run(
        [BIN, "mutate", path, "--timeout-ms", "30000"], capture_output=True, check=False
    )
    data = json.loads(proc.stdout)
    data.pop("mutants", None)
    if "baseline" in data:
        data["proof"] = data.pop("baseline")["status"]
    else:
        data["proof"] = "PROVED" if "total" in data else data["status"]
    return data


def grade(folder):
    rows = []
    for k, s in SPECS.items():
        path = BASE / "cases" / (k + ".py")
        points = grid(k)
        public = {(a, r) for a, r, _ in CASES[k]["examples"]}
        assert not evaluate(s["source"], s, public)
        initial = evaluate(s["source"], s, points)
        assert set(s["probes"].values()) <= initial.keys() and not public.intersection(
            initial
        )
        before = audit(path)
        for arm in ["control", "mcp"]:
            tag = folder / f"{k}-{arm}"
            trial = json.loads(tag.with_suffix(".json").read_text())
            file = tag.with_suffix(".py")
            assert (
                hashlib.sha256(path.read_bytes()).hexdigest() == trial["source_sha256"]
            )
            assert (
                hashlib.sha256(file.read_bytes()).hexdigest() == trial["final_sha256"]
            )
            errors = evaluate(file.read_text(), s, sorted(set(points) | public))
            missed = [label for label, p in s["probes"].items() if p in errors]
            row = {
                "case": k,
                "arm": arm,
                "title": s["title"],
                "hidden": len(set(points) - public),
                "initial_failures": len(initial),
                "missed": missed,
                "failed_hidden": len(errors.keys() - public),
                "failed_public": len(errors.keys() & public),
                "regressions": len(errors.keys() - initial.keys()),
                "first_errors": [[a, r, errors[a, r]] for a, r in list(errors)[:3]],
                "solved": not errors
                and trial["tests_unchanged"]
                and trial["status"] == "completed",
                "before": before,
                "after": audit(file),
            }
            rows.append(row)
            print(k, arm, row["solved"], missed, row["after"]["status"], flush=True)
    (folder / "grades.json").write_text(
        json.dumps(rows, indent=2, ensure_ascii=False) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    grade(parser.parse_args().folder)
