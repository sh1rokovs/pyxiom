"""Isolated CPython worker. Rust approves the candidate before requesting timings."""

import ast
import copy
import difflib
import io
import json
import statistics
import sys
import time
import tokenize
from collections.abc import Callable, Mapping, Sequence
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .aggregation import aggregate

Timings = Mapping[str, Sequence[float]]


def names(node: ast.AST) -> set[str]:
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


class Rewrite(ast.NodeTransformer):
    def __init__(self, helpers=None):
        self.helpers = helpers or {}
        self.available = {}
        self.changes = []

    def visit_Call(self, node):
        if not isinstance(node.func, ast.Name) or node.func.id not in self.helpers:
            return node
        helper = self.helpers[node.func.id]
        if (
            node.keywords
            or len(node.args) != len(helper.args.args)
            or any(not isinstance(a, (ast.Name, ast.Constant)) for a in node.args)
        ):
            return node
        bindings = {arg.arg: value for arg, value in zip(helper.args.args, node.args)}
        value = helper.body[0].value
        if not names(value) <= bindings.keys():
            return node

        class Substitute(ast.NodeTransformer):
            def visit_Name(self, n):
                return copy.deepcopy(bindings[n.id])

        self.changes.append("inline_helper")
        return Substitute().visit(copy.deepcopy(value))

    def visit_BinOp(self, node):
        key = ast.dump(node)
        if key in self.available:
            self.changes.append("reuse_expression")
            return ast.Name(self.available[key][0], ast.Load())
        self.generic_visit(node)
        a, b = node.left, node.right
        if isinstance(a, ast.Constant) and isinstance(b, ast.Constant):
            if type(a.value) is int and type(b.value) is int:
                x, y = a.value, b.value
                if max(x.bit_length(), y.bit_length()) < 256:
                    ops = {
                        ast.Add: lambda: x + y,
                        ast.Sub: lambda: x - y,
                        ast.Mult: lambda: x * y,
                        ast.FloorDiv: lambda: x // y,
                    }
                    if type(node.op) in ops:
                        self.changes.append("fold_constants")
                        return ast.Constant(ops[type(node.op)]())
        if isinstance(b, ast.Constant) and (
            b.value == 0
            and isinstance(node.op, (ast.Add, ast.Sub))
            or b.value == 1
            and isinstance(node.op, (ast.Mult, ast.FloorDiv))
        ):
            self.changes.append("identity")
            return a
        return node

    def block(self, body):
        result = []
        for node in body:
            if isinstance(node, ast.If):
                node.test = self.visit(node.test)
                before = self.available.copy()
                node.body = self.block(node.body)
                self.available = before
                node.orelse = self.block(node.orelse)
                self.available = {}
                if ast.dump(ast.Module(node.body, [])) == ast.dump(ast.Module(node.orelse, [])):
                    result.extend(node.body)
                    self.changes.append("equal_branches")
                    continue
            elif isinstance(node, ast.Assign):
                original = node.value
                key = ast.dump(original)
                deps = names(original)
                node.value = self.visit(original)
                assigned = set().union(*(names(t) for t in node.targets))
                self.available = {k: v for k, v in self.available.items() if not assigned & v[1]}
                if isinstance(original, ast.BinOp) and len(assigned) == 1 and not deps & assigned:
                    self.available[key] = (next(iter(assigned)), deps | assigned)
            else:
                self.visit(node)
            result.append(node)
            if isinstance(node, ast.Return):
                if node is not body[-1]:
                    self.changes.append("after_return")
                break
        return result

    def remove_dead(self, body):
        live = set()
        kept = []
        for node in reversed(body):
            if (
                isinstance(node, ast.Assign)
                and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
            ):
                name = node.targets[0].id
                if name not in live:
                    self.changes.append("dead_assignment")
                    continue
                live.discard(name)
                live.update(names(node.value))
            else:
                live.update(names(node))
            kept.append(node)
        return kept[::-1]


def candidates(source: str, name: str) -> dict[str, Any]:
    tree = ast.parse(source)
    functions = [f for f in tree.body if isinstance(f, ast.FunctionDef)]
    fn = next(f for f in functions if f.name == name)
    first = fn.body[0].lineno - 1
    end = fn.end_lineno
    assert end is not None
    lines = source.splitlines(True)
    indent = lines[first][: fn.body[0].col_offset]
    if (
        indent.strip()
        or not indent
        or any(
            t.type == tokenize.COMMENT and first < t.start[0] <= end
            for t in tokenize.generate_tokens(io.StringIO(source).readline)
        )
    ):
        return {
            "reason": "Cannot safely replace inline body or preserve body comments",
            "items": [],
        }

    def render(body):
        value = ast.unparse(ast.Module(body, []))
        text = "\n".join(indent + s if s else "" for s in value.splitlines())
        return (
            "".join(lines[:first])
            + text
            + ("\n" if lines[end - 1].endswith("\n") else "")
            + "".join(lines[end:])
        )

    helpers = {
        f.name: f
        for f in functions
        if f is not fn
        and len(f.body) == 1
        and isinstance(f.body[0], ast.Return)
        and not any(isinstance(n, ast.Call) for n in ast.walk(f.body[0]))
        and sum(1 for _ in ast.walk(f.body[0])) <= 32
    }
    rw = Rewrite(helpers)
    body = rw.remove_dead(rw.block(copy.deepcopy(fn.body)))
    items: list[dict[str, Any]] = []

    def add(nodes, changes):
        text = render(nodes)
        if changes and text != source and all(t["source"] != text for t in items):
            items.append(
                dict(
                    source=text,
                    changes=sorted(set(changes)),
                    diff="".join(
                        difflib.unified_diff(
                            source.splitlines(True),
                            text.splitlines(True),
                            "original",
                            "candidate",
                        )
                    ),
                )
            )

    # A branch may be unreachable under requires. These are only hypotheses,
    # and are discarded unless Z3 proves the entire module equivalent.
    for i, node in enumerate(body):
        if isinstance(node, ast.If):
            for branch in (node.body, node.orelse):
                trial = body[:i] + branch + body[i + 1 :]
                if trial:
                    add(trial, rw.changes + ["remove_branch"])
            break
    add(body, rw.changes)
    return {"items": items}


def checked_tree(source: str) -> ast.Module:
    tree = ast.parse(source)
    allowed = (
        ast.Module,
        ast.FunctionDef,
        ast.arguments,
        ast.arg,
        ast.Return,
        ast.Assign,
        ast.If,
        ast.Name,
        ast.Constant,
        ast.Tuple,
        ast.Load,
        ast.Store,
        ast.BinOp,
        ast.UnaryOp,
        ast.BoolOp,
        ast.Compare,
        ast.Call,
        ast.Add,
        ast.Sub,
        ast.Mult,
        ast.FloorDiv,
        ast.UAdd,
        ast.USub,
        ast.And,
        ast.Or,
        ast.Not,
        ast.Eq,
        ast.NotEq,
        ast.Lt,
        ast.LtE,
        ast.Gt,
        ast.GtE,
        ast.Subscript,
    )
    functions = {f.name for f in tree.body if type(f) is ast.FunctionDef}
    for f in tree.body:
        if (
            type(f) is not ast.FunctionDef
            or f.decorator_list
            or f.args.defaults
            or f.args.kwonlyargs
            or f.type_params
        ):
            raise ValueError("Unsupported definition")
        f.returns = None
        for arg in f.args.args:
            arg.annotation = None
    for node in ast.walk(tree):
        if type(node) not in allowed:
            raise ValueError("Unsupported benchmark operation")
        if isinstance(node, ast.Call) and (
            not isinstance(node.func, ast.Name) or node.func.id not in functions
        ):
            raise ValueError("Unknown callee")
        if isinstance(node, ast.Constant) and type(node.value) not in (int, bool):
            raise ValueError("Unsupported constant")
    return tree


def load(source: str, name: str) -> Callable[[int, int], tuple[int, int]]:
    tree = checked_tree(source)
    env: dict[str, Any] = {"__builtins__": {}}
    exec(compile(tree, "<verified>", "exec"), env)
    return env[name]


def measure(source, candidate, name, samples):
    functions = [load(text, name) for text in (source, candidate)]
    cases = [(a, r) for a, r, _ in samples]
    for fn in functions:
        for a, r, expected in samples:
            value = fn(a, r)
            if (
                type(value) is not tuple
                or not all(type(x) is int for x in value)
                or list(value) != expected
            ):
                raise ValueError("CPython result disagrees with verifier")

    def run(fn, n):
        start = time.perf_counter_ns()
        for _ in range(n):
            for a, r in cases:
                fn(a, r)
        return time.perf_counter_ns() - start

    n = 1
    while run(functions[0], n) < 5_000_000:
        n *= 2
    run(functions[1], n)
    timings: list[list[float]] = [[], []]
    for i in range(10):
        for j in (i % 2, 1 - i % 2):
            timings[j].append(run(functions[j], n) / (n * len(cases)))
    old, new = map(statistics.median, timings)
    wins = sum(b < a for a, b in zip(*timings))
    return dict(
        before_ns=old,
        after_ns=new,
        speedup=old / new,
        wins=wins,
        rounds=10,
        calls_per_round=n * len(cases),
        inputs=len(cases),
        accepted=wins >= 8 and new <= 0.97 * old,
    )


def profile(path: str) -> dict[str, dict[str, dict[str, float]]]:
    import os
    import pstats

    rows: dict[str, dict[str, dict[str, float]]] = {}
    stats = pstats.Stats(path).stats  # type: ignore[attr-defined]  # Raw keys retain source paths.
    for (filename, line, name), (_, calls, _, cumulative, _) in stats.items():
        if filename.endswith(".py"):
            rows.setdefault(os.path.realpath(filename), {})[f"{line}:{name}"] = dict(
                calls=calls, cumulative_s=cumulative
            )
    return rows


def elapsed(fn, cases, n):
    start = time.perf_counter_ns()
    for _ in range(n):
        for a, r in cases:
            fn(a, r)
    return time.perf_counter_ns() - start


def calibrate(fn, cases):
    n = 1
    while elapsed(fn, cases, n) < 3_000_000:
        n *= 2
    return n


def cost(source, name, samples):
    fn = load(source, name)
    cases = [(a, r) for a, r, _ in samples]
    n = calibrate(fn, cases)
    return dict(ns=statistics.median(elapsed(fn, cases, n) for _ in range(3)) / (len(cases) * n))


def faster(times: Timings, key: str, base: str) -> bool:
    a, b = times[key], times[base]
    return (
        statistics.median(a) <= 0.97 * statistics.median(b)
        and sum(x < y for x, y in zip(a, b)) >= 10
    )


def select(times: Timings) -> tuple[str, str]:
    best = min(
        (k for k in times if k.startswith("python_") and faster(times, k, "original")),
        default="original",
        key=lambda k: statistics.median(times[k]),
    )
    native = "rust" in times and faster(times, "rust", "original") and faster(times, "rust", best)
    return best, "rust" if native else best


def race(source, name, samples, variants, library):
    import importlib.util

    functions = {"original": load(source, name)}
    for i, variant in enumerate(variants):
        functions[f"python_{i}"] = load(variant["source"], name)
    native_error = None
    if library:
        try:
            spec = importlib.util.spec_from_file_location("pyxiom_native", library)
            if spec is None or spec.loader is None:
                raise ImportError(f"No native loader for {library}")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            module.__dict__["fallback"] = functions["original"]
            functions["rust"] = module.split_payment
        except (ImportError, OSError) as e:
            native_error = str(e)
    cases = [(a, r) for a, r, _ in samples]
    for key, fn in list(functions.items()):
        for a, r, expected in samples:
            value = fn(a, r)
            if (
                type(value) is not tuple
                or not all(type(x) is int for x in value)
                or list(value) != expected
            ):
                if key == "rust":
                    native_error = f"Native mismatch at ({a}, {r})"
                    del functions[key]
                    break
                raise ValueError(f"{key} disagrees with verifier at ({a}, {r})")
    n = calibrate(functions["original"], cases)
    keys = list(functions)
    times: dict[str, list[float]] = {k: [] for k in keys}
    for fn in functions.values():
        elapsed(fn, cases, n)
    for i in range(12):
        start = i % len(keys)
        for key in keys[start:] + keys[:start]:
            times[key].append(elapsed(functions[key], cases, n) / (len(cases) * n))
    python, winner = select(times)
    medians = {k: statistics.median(v) for k, v in times.items()}
    return dict(
        choice="python" if winner.startswith("python_") else winner,
        python_index=int(python.split("_")[1]) if python != "original" else None,
        median_ns=medians,
        speedup=medians["original"] / medians[winner],
        inputs=len(cases),
        rounds=12,
        calls_per_round=n * len(cases),
        native_error=native_error,
        python_equivalent=len(variants),
    )


if __name__ == "__main__":
    req = json.load(sys.stdin)
    action = req.pop("action")
    if action == "aggregate":
        # Rust embeds both modules in the isolated worker. Also allow running
        # this script directly from the source tree.
        if not TYPE_CHECKING and "aggregate" not in globals():
            from aggregation import aggregate
        result = aggregate(load, checked_tree, **req)
    else:
        actions: dict[str, Callable[..., Any]] = {
            "candidates": candidates,
            "measure": measure,
            "profile": profile,
            "cost": cost,
            "race": race,
        }
        result = actions[action](**req)
    print(json.dumps(result))
