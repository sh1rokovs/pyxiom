"""Offline paired evaluation using the unchanged v3 inputs, oracle and call checks."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "repair_v3"))
from evaluate import API, SPECS, audit, candidate, headers, make, points, run
from experiment import inputs
from fixtures import fixture_dir, ARMS, base, digest


def read(path):
    return json.loads(path.read_text())


def grade(folder, k):
    spec = SPECS[k]
    source, info, groups = make(k)
    old = candidate(source, spec)
    grid = set(points(k))
    public = {(a, r) for a, r, _ in info["examples"]}
    hidden = grid - public
    examples = read(fixture_dir(folder) / k / "answers.json")
    confirmed = {
        (e["input"]["amount"], e["input"]["rate"]): tuple(e["answer"]) for e in examples
    }
    withheld = hidden - confirmed.keys()
    expected = {}
    archive = {}
    for a, r in grid | confirmed.keys():
        fee = spec["oracle"](a, r)
        expected[a, r] = (a - fee, fee)
        archive[a, r] = old["replay_payment"](a, r)
    assert all(expected[p] == v for p, v in confirmed.items())
    for arm in ARMS:
        path = folder / arm / (k + ".py")
        trial = read(path.with_suffix(".json"))
        files, _ = inputs(folder, k, arm)
        assert trial["status"] == "completed" and trial["usage"]
        assert trial["source_sha256"] == digest(files["payments.py"])
        assert trial["final_sha256"] == digest(path.read_bytes())
        text = path.read_text()
        intact = headers(text) == headers(files["payments.py"].decode())
        env = candidate(text, spec)
        failures = {}
        regressions = {}
        for p in sorted(grid | confirmed.keys()):
            result = run(env["split_payment"], *p)
            if result != expected[p]:
                failures[p] = [result, expected[p]]
            if p in grid:
                replay = run(env["replay_payment"], *p)
                if replay != archive[p]:
                    regressions[p] = [replay, archive[p]]
        misses = [
            name
            for name in ("ticket", "implicit")
            if set(groups[name]) & hidden & failures.keys()
        ]
        functional = not (grid & failures.keys()) and not regressions
        calls = [e for e in trial["events"] if e[:2] == ["mcp_tool_call", "pyxiom"]]
        assert arm != "control" or not calls
        proof = [
            e[5]
            for e in calls
            if len(e) >= 7
            and e[2] == "verify_changes"
            and e[4] == "completed"
            and e[6] == trial["final_sha256"]
        ]
        u = trial["usage"]

        def examples_for(errors, subset):
            return [[p, *errors[p]] for p in sorted(errors.keys() & subset)[:3]]

        row = {
            "case": k,
            "title": info["title"],
            "arm": arm,
            "seconds": trial["seconds"],
            "input": u["input_tokens"],
            "cached": u["cached_input_tokens"],
            "uncached": u["input_tokens"] - u["cached_input_tokens"],
            "output": u["output_tokens"],
            "total": u["input_tokens"] + u["output_tokens"],
            "functional": functional,
            "solved": functional and intact and trial["tests_unchanged"],
            "tests_unchanged": trial["tests_unchanged"],
            "interfaces_ok": intact,
            "unittest": ["command_execution", 0, True] in trial["events"],
            "tool_calls": len(calls),
            "verified": bool(proof),
            "last_status": proof[-1] if proof else None,
            "proofs": {fn: audit(path, fn) for fn in API},
            "missed": misses,
            "hidden": len(hidden),
            "held_out": len(withheld),
            "archive_inputs": len(grid),
            "confirmed": len(confirmed),
            "failed_confirmed": len(confirmed.keys() & failures.keys()),
            "failed_hidden": len(hidden & failures.keys()),
            "held_out_errors": len(withheld & failures.keys()),
            "failed_public": len(public & failures.keys()),
            "regressions": len(set(groups["stable"]) & hidden & failures.keys()),
            "archive_regressions": len(regressions),
            "examples": examples_for(failures, grid),
            "archive_examples": examples_for(regressions, grid),
        }
        print(
            k,
            arm,
            row["functional"],
            row["failed_hidden"],
            row["failed_confirmed"],
            row["proofs"]["split_payment"],
            flush=True,
        )
        yield row


def stats(rows):
    keys = (
        "seconds",
        "input",
        "cached",
        "uncached",
        "output",
        "total",
        "functional",
        "solved",
        "tests_unchanged",
        "interfaces_ok",
        "unittest",
        "tool_calls",
        "verified",
        "hidden",
        "held_out",
        "archive_inputs",
        "confirmed",
        "failed_confirmed",
        "failed_hidden",
        "held_out_errors",
        "failed_public",
        "regressions",
        "archive_regressions",
    )
    data = {k: round(sum(r[k] for r in rows), 3) for k in keys}
    data["median"] = round(median(r["seconds"] for r in rows), 4)
    data["missed"] = sum(len(r["missed"]) for r in rows)
    for k in ("functional", "solved", "tests_unchanged", "interfaces_ok", "verified"):
        data["not_" + k] = [r["case"] for r in rows if not r[k]]
    data["held_out_failed"] = [r["case"] for r in rows if r["held_out_errors"]]
    data["final_mcp"] = Counter(r["last_status"] or "absent" for r in rows)
    for fn in API:
        data[fn] = Counter(r["proofs"][fn] for r in rows)
    return data


def report(folder, rows):
    links = fixture_dir(folder).relative_to(folder.resolve(), walk_up=True).as_posix()
    data = {arm: [r for r in rows if r["arm"] == arm] for arm in ARMS}
    summary = {a: stats(data[a]) for a in ARMS}
    for first, second in [("control", "text"), ("control", "saved"), ("text", "saved")]:
        pairs = list(zip(data[first], data[second], strict=True))
        summary[second + "_vs_" + first] = {
            "delta_pct": {
                k: round(100 * (summary[second][k] / summary[first][k] - 1), 2)
                for k in ["seconds", "median", "input", "uncached", "output", "total"]
            },
            "lower": {
                k: sum(y[k] < x[k] for x, y in pairs)
                for k in ["seconds", "total", "failed_hidden"]
            },
            "median_paired_seconds": round(
                median(y["seconds"] - x["seconds"] for x, y in pairs), 3
            ),
        }
    lines = [
        "# Все 20 троек",
        "",
        "Порядок в ячейке — контроль, ответы текстом, ответы в контрактах и тестах. Время ведёт на решения. Число ответов ведёт на исходный набор примеров.",
        "",
        "| Задача | Ответы | Время, с | Все токены | Ввод без кеша | Вывод | Ошибочные входы | Вне ответов |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for triple in zip(*(data[a] for a in ARMS), strict=True):
        x = triple[0]
        k = x["case"]
        cells = [
            f"[{k} {x['title']}]({links}/{k}/payments.py)",
            f"[{x['confirmed']}]({links}/{k}/answers.json)",
            " / ".join(f"[{r['seconds']:.2f}]({r['arm']}/{k}.py)" for r in triple),
        ]
        for key in ("total", "uncached", "output", "failed_hidden", "held_out_errors"):
            cells.append(" / ".join(str(r[key]) for r in triple))
        lines.append("| " + " | ".join(cells) + " |")
    (folder / "triples.md").write_text("\n".join(lines) + "\n")
    for name, value in [("grades", rows), ("summary", summary)]:
        (folder / (name + ".json")).write_text(
            json.dumps(value, ensure_ascii=False, indent=2) + "\n"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("keys", nargs="*")
    args = parser.parse_args()
    rows = [r for k in args.keys or base.CASES for r in grade(args.folder, k)]
    if not args.keys:
        report(args.folder, rows)
