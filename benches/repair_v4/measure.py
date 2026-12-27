"""Run the unchanged v3 evaluator on two pairs sharing a fresh control."""

import argparse
import json
import shutil
import sys
from collections import Counter
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "repair_v3"))
from evaluate import SPECS, candidate, evaluate, make, points, run
from summarize import collect, read, stats

ARMS = ("control", "questions", "answered")


def filenames(k, arm):
    return f"{k}-" + ("control" if arm == "control" else "mcp")


def grade(folder, k):
    with TemporaryDirectory() as td:
        work = Path(td)
        rows = {}
        for arm in ARMS:
            for suffix in (".py", ".json"):
                file = filenames(k, arm) + suffix
                shutil.copyfile(folder / arm / file, work / file)
            if arm == "control":
                continue
            control, treatment = collect(work, list(evaluate(work, k)))
            rows["control"] = control
            rows[arm] = treatment
    return rows


def questions(folder, k, rows):
    spec = SPECS[k]
    answers = set()
    for arm, r in rows.items():
        path = folder / arm / (k + ".jsonl")
        reports = (
            list(map(json.loads, path.read_text().splitlines()))
            if path.exists()
            else []
        )
        trial = read(folder / arm / (filenames(k, arm) + ".json"))
        revisions = [
            e[6]
            for e in trial["events"]
            if len(e) >= 7 and e[2] == "clarify_requirements"
        ]
        assert sorted(revisions) == sorted(d["revision"] for d in reports)
        seen = set()
        bad = set()
        corrected = set()
        responses = set()
        contradicted = set()
        first = {}
        for d in reports:
            assert len(d["questions"]) <= 5
            for q in d["questions"]:
                a, rte = q["input"]["amount"], q["input"]["rate"]
                p = (a, rte)
                seen.add(p)
                fee = spec["oracle"](a, rte)
                expected = [a - fee, fee]
                if q["original"] != expected:
                    bad.add(p)
                if "simulated_answer" in q:
                    assert arm == "answered" and q["simulated_answer"] == expected
                    responses.add(p)
                    if q["original"] != expected:
                        contradicted.add(p)
                    first.setdefault(p, q)
        assert len(responses) <= 5
        answers.update(responses)
        env = candidate((folder / arm / (filenames(k, arm) + ".py")).read_text(), spec)
        for p in contradicted:
            fee = spec["oracle"](*p)
            if run(env["split_payment"], *p) == (p[0] - fee, fee):
                corrected.add(p)
        r["clarification"] = {
            "calls": len(reports),
            "unique_inputs": len(seen),
            "differing_inputs": len(bad),
            "answered": len(responses),
            "contradictions": len(contradicted),
            "corrected": len(corrected),
            "answered_inputs": sorted(responses),
            "contradicting_inputs": sorted(contradicted),
            "initial_status": reports[0]["status"] if reports else None,
            "first_mismatch": next(
                (q for q in first.values() if q["original"] != q["simulated_answer"]),
                None,
            ),
        }
    public = {(a, r) for a, r, _ in make(k)[1]["examples"]}
    overlap = (set(points(k)) - public) & answers
    for arm, r in rows.items():
        env = candidate((folder / arm / (filenames(k, arm) + ".py")).read_text(), spec)
        errors = 0
        for a, rte in overlap:
            fee = spec["oracle"](a, rte)
            errors += run(env["split_payment"], a, rte) != (a - fee, fee)
        r["held_out"] = r["hidden"] - len(overlap)
        r["held_out_errors"] = r["failed_hidden"] - errors
        r["group"] = arm


def totals(data):
    result = stats(data)
    for field in ("test_contracts", "both_on_final"):
        result.pop(field)
    result["both_on_final"] = sum(
        {"verify_changes", "clarify_requirements"} <= r["checks"].keys() for r in data
    )
    result["clarify_status"] = Counter(
        r["checks"].get("clarify_requirements", "absent") for r in data
    )
    for key in (
        "calls",
        "unique_inputs",
        "differing_inputs",
        "answered",
        "contradictions",
        "corrected",
    ):
        result[key] = sum(r["clarification"][key] for r in data)
    for key in ("held_out", "held_out_errors"):
        result[key] = sum(r[key] for r in data)
    for key in ("unique_inputs", "differing_inputs", "contradictions", "corrected"):
        result[key + "_cases"] = [r["case"] for r in data if r["clarification"][key]]
    result["held_out_failed"] = [r["case"] for r in data if r["held_out_errors"]]
    return result


def report(folder, rows):
    data = {arm: [triple[arm] for triple in rows] for arm in ARMS}
    summary = {arm: totals(data[arm]) for arm in ARMS}
    for left, right in (
        ("control", "questions"),
        ("control", "answered"),
        ("questions", "answered"),
    ):
        pairs = list(zip(data[left], data[right], strict=True))
        summary[right + "_vs_" + left] = {
            "pct": {
                k: round(100 * (summary[right][k] / summary[left][k] - 1), 2)
                for k in ("seconds", "median", "total", "uncached", "output", "input")
            },
            "lower": {
                k: sum(b[k] < a[k] for a, b in pairs)
                for k in ("seconds", "total", "failed_hidden")
            },
            "median_paired_time": round(
                median(b["seconds"] - a["seconds"] for a, b in pairs), 3
            ),
            "fixed": [
                a["case"] for a, b in pairs if not a["functional"] and b["functional"]
            ],
            "lost": [
                a["case"] for a, b in pairs if a["functional"] and not b["functional"]
            ],
        }
    lines = [
        "# Результаты по задачам",
        "",
        "В каждой тройке сначала контроль, затем вопросы без ответов, затем вопросы с имитацией ответов. Время ведёт на файлы решений. Последний столбец показывает количество разных входов с ответами и сколько раз ответ противоречил расчёту на момент запроса.",
        "",
        "| Тариф | Время, с | Все токены | Ввод без кеша | Вывод | Ошибочные скрытые входы | Ответов / противоречий |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for triple in rows:
        k = triple["control"]["case"]
        parts = [f"[{k} {SPECS[k]['title']}](../../benches/repair_v3/cases/{k}.py)"]
        parts.append(
            " / ".join(
                f"[{triple[g]['seconds']:.2f}]({g}/{filenames(k, g)}.py)" for g in ARMS
            )
        )
        for key in ("total", "uncached", "output", "failed_hidden"):
            parts.append(" / ".join(str(triple[g][key]) for g in ARMS))
        q = triple["answered"]["clarification"]
        link = f"answered/{k}.jsonl"
        label = f"{q['answered']} / {q['contradictions']}"
        parts.append(f"[{label}]({link})" if (folder / link).exists() else label)
        lines.append("| " + " | ".join(parts) + " |")
    (folder / "triples.md").write_text("\n".join(lines) + "\n")
    for file, value in (("grades", rows), ("summary", summary)):
        (folder / (file + ".json")).write_text(
            json.dumps(value, indent=2, ensure_ascii=False) + "\n"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("keys", nargs="*")
    args = parser.parse_args()
    rows = []
    for k in args.keys or SPECS:
        triple = grade(args.folder, k)
        questions(args.folder, k, triple)
        rows.append(triple)
        print(
            k,
            [
                (r["failed_hidden"], r["clarification"]["contradictions"])
                for r in triple.values()
            ],
        )
    if not args.keys:
        report(args.folder, rows)
