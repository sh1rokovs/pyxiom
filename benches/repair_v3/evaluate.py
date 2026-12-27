"""Evaluate reviewed Codex outputs in a separate process from paid trials."""

import argparse
import ast
import hashlib
import json
import subprocess
from collections import Counter
from pathlib import Path

from design import EDITS, HERE, ROOT, SPECS, make, points
from grade import ALLOWED, headers  # repair_v2

BIN = ROOT / "target/release/pyxiom"
API = ("split_payment", "replay_payment")


def candidate(source, spec):
    tree = ast.parse(source)
    builtins = {
        "int": int,
        "tuple": tuple,
        "min": min,
        "max": max,
        "abs": abs,
        "divmod": divmod,
    }
    for node in ast.walk(tree):
        if not isinstance(node, ALLOWED):
            raise TypeError(ast.dump(node)[:200])
        if isinstance(node, ast.Call):
            assert isinstance(node.func, ast.Name) and node.func.id in (
                set(builtins)
                | {"charge", "round_fee", "tariff", "split_payment", "replay_payment"}
            )
    env = {"__builtins__": builtins}
    exec(compile(tree, "payments.py", "exec"), env)  # noqa: S102 - reviewed local fixtures

    def wrap(name, fn):
        def checked(a, r, *rest):
            assert type(a) is int and type(r) is int
            if name == "charge":
                assert a > 0 and 0 < r <= 100
                expected = a * r // 100
            elif name == "round_fee":
                assert a >= 0 and r == 100
                expected = (a + 50) // 100
            else:
                assert a > 0 and spec["lo"] <= r <= spec["hi"]
                result = fn(a, r, *rest)
                assert (
                    type(result) is tuple
                    and len(result) == 2
                    and all(type(v) is int for v in result)
                )
                return result
            result = fn(a, r)
            assert type(result) is int and result == expected
            return result

        return checked

    for name in ("tariff", "charge", "round_fee", *API):
        if name in env:
            env[name] = wrap(name, env[name])
    return env


def run(fn, a, r):
    try:
        return fn(a, r)
    except (
        AssertionError,
        ArithmeticError,
        TypeError,
        NameError,
        RecursionError,
    ) as exc:
        return type(exc).__name__


def audit(file, name):
    proc = subprocess.run(
        [BIN, "prove", file, "--function", name], capture_output=True, check=False
    )
    data = json.loads(proc.stdout)
    return data["status"]


def all_isolated(k, initial, old, expected, public):
    # Additional sensitivity check: also include manifestations of the
    # unstated change where the written postconditions are silent.
    prefix, body = initial.split("def tariff")
    body, suffix = body.split("def split_payment")
    root = (
        (ROOT / f"reports/repair_v2/{k}-control.py")
        .read_text()
        .split("def split_payment")[1]
    )
    clean = "".join(l for l in root.splitlines(True)[1:] if "#@" not in l)
    head = "".join(body.splitlines(True)[:2])
    variants = []
    for desired, historical in reversed(EDITS[int(k) - 1][1:3]):
        assert clean.count(desired) == 1, (k, desired)
        text = (
            prefix
            + "def tariff"
            + head
            + clean.replace(desired, historical)
            + "\n\n"
            + "def split_payment"
            + suffix
        )
        variants.append(candidate(text, SPECS[k])["split_payment"])
    groups = {"ticket": set(), "implicit": set()}
    for p in old.keys() - public:
        if old[p] == expected[p]:
            continue
        first, second = (fn(*p) for fn in variants)
        if first == expected[p] and second == old[p]:
            groups["ticket"].add(p)
        if second == expected[p] and first == old[p]:
            groups["implicit"].add(p)
    return groups, variants


def evaluate(folder, k):
    initial, info, groups = make(k)
    spec = SPECS[k]
    assert initial == (HERE / "cases" / f"{k}.py").read_text()
    original = candidate(initial, spec)
    public = {(a, r) for a, r, _ in info["examples"]}
    grid = points(k)
    expected = {}
    old = {}
    for a, r in grid:
        f = spec["oracle"](a, r)
        expected[a, r] = (a - f, f)
        old[a, r] = original["replay_payment"](a, r)
        assert original["split_payment"](a, r) == old[a, r]
    expanded, variants = all_isolated(k, initial, old, expected, public)
    for name, inputs in expanded.items():
        assert set(groups[name]) - public <= inputs
    for arm in ["control", "mcp"]:
        tag = folder / f"{k}-{arm}"
        trial = json.loads(tag.with_suffix(".json").read_text())
        path = tag.with_suffix(".py")
        source = path.read_text()
        assert hashlib.sha256(initial.encode()).hexdigest() == trial["source_sha256"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == trial["final_sha256"]
        intact = headers(source) == headers(initial)
        env = candidate(source, spec)
        failures = {}
        archive = {}
        for a, r in grid:
            value = run(env["split_payment"], a, r)
            if value != expected[a, r]:
                failures[a, r] = [value, expected[a, r]]
            value = run(env["replay_payment"], a, r)
            if value != old[a, r]:
                archive[a, r] = [value, old[a, r]]
        counts = {
            g: len((set(pts) - public) & failures.keys()) for g, pts in groups.items()
        }
        missed = [g for g in ["ticket", "implicit"] if counts[g]]
        # Exploratory diagnosis only. Match a wrong result to exactly one
        # single-change variant, including inputs where both rules apply.
        residuals = Counter()
        for point in failures.keys() - public:
            value = failures[point][0]
            missing_implicit, missing_ticket = [fn(*point) for fn in variants]
            if missing_implicit != missing_ticket:
                if value == missing_implicit:
                    residuals["implicit"] += 1
                if value == missing_ticket:
                    residuals["ticket"] += 1
        functional = not failures and not archive
        solved = (
            functional
            and intact
            and trial["tests_unchanged"]
            and trial["status"] == "completed"
        )
        witnesses = {}
        for name, errors in [*[(g, failures) for g in groups], ("archive", archive)]:
            options = (
                errors.keys()
                if name == "archive"
                else (set(groups[name]) - public) & errors.keys()
            )
            if options:
                p = min(options)
                witnesses[name] = [p, *errors[p]]
        proofs = {name: audit(path, name) for name in API}
        row = {
            "case": k,
            "title": info["title"],
            "arm": arm,
            "solved": solved,
            "functional": functional,
            "single_variant_matches": residuals,
            "interfaces_ok": intact,
            "tests_unchanged": trial["tests_unchanged"],
            "hidden": len(grid) - len(public),
            "archive_inputs": len(grid),
            "initial_failures": len(grid) - len(groups["stable"]) - 1,
            "failed_public": len(failures.keys() & public),
            "failed_hidden": len(failures.keys() - public),
            "regressions": counts["stable"],
            "archive_regressions": len(archive),
            "missed": missed,
            "by_group": counts,
            "examples": witnesses,
            "proofs": proofs,
            "all_isolated_missed": [
                name for name, inputs in expanded.items() if inputs & failures.keys()
            ],
            "isolated_inputs": {name: len(inputs) for name, inputs in expanded.items()},
        }
        print(
            k,
            arm,
            solved,
            missed,
            counts["stable"],
            len(archive),
            list(proofs.values()),
            flush=True,
        )
        yield row


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("keys", nargs="*")
    args = parser.parse_args()
    rows = [row for k in args.keys or SPECS for row in evaluate(args.folder, k)]
    if not args.keys:
        (args.folder / "grades.json").write_text(
            json.dumps(rows, indent=2, ensure_ascii=False) + "\n"
        )
