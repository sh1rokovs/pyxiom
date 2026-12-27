"""Same hidden grid and archive checks, with a separate rule coverage audit."""

import json
import sys
from pathlib import Path
from statistics import median

from experiment6 import ARMS, base, inputs
from sensitivity import selected, bounds
import score as previous

previous.inputs = inputs
previous.ARMS = ARMS


def evaluate(folder, cases):
    plans = previous.read(folder / "reviews.json")
    for k in cases:
        rule = selected(plans[k])
        domain = bounds(rule) if rule else set()
        public = {(a, r) for a, r, _ in base.CASES[k]["examples"]}
        confirmed = {
            (x["input"]["amount"], x["input"]["rate"])
            for x in previous.read(previous.fixture_dir(folder) / k / "answers.json")
        }
        outside = set(previous.points(k)) - domain - public - confirmed
        spec = previous.SPECS[k]
        for row in previous.grade(folder, k):
            source = (folder / row["arm"] / (k + ".py")).read_text()
            fn = previous.candidate(source, spec)["split_payment"]

            def wrong(p):
                fee = spec["oracle"](*p)
                return previous.run(fn, *p) != (p[0] - fee, fee)

            row["approved"] = bool(rule)
            row["new_domain"] = len(domain - confirmed)
            row["domain_errors"] = sum(map(wrong, domain - confirmed))
            row["unseen_grid"] = len(outside)
            overlap = (set(previous.points(k)) - public - confirmed) & domain
            row["unseen_errors"] = row["held_out_errors"] - sum(map(wrong, overlap))
            yield row


def summarize(rows):
    groups = {arm: [r for r in rows if r["arm"] == arm] for arm in ARMS}
    result = {}
    for arm, group in groups.items():
        data = previous.stats(group)
        for key in ("new_domain", "domain_errors", "unseen_grid", "unseen_errors"):
            data[key] = sum(r[key] for r in group)
        result[arm] = data
    for left, right in [("control", "saved"), ("control", "rules"), ("saved", "rules")]:
        pairs = list(zip(groups[left], groups[right], strict=True))
        result[right + "_vs_" + left] = {}
        for metric in ("seconds", "total", "uncached", "output"):
            deltas = [b[metric] - a[metric] for a, b in pairs]
            result[right + "_vs_" + left][metric] = dict(
                sum_delta_pct=round(100 * sum(deltas) / result[left][metric], 2),
                median_delta=round(median(deltas), 4),
                lower=sum(d < 0 for d in deltas),
            )
    return result


def save(folder, rows):
    summary = {
        group: summarize([r for r in rows if flag is None or r["approved"] == flag])
        for group, flag in [("all", None), ("approved", True), ("unchanged", False)]
    }
    for name, obj in [("grades", rows), ("summary", summary)]:
        (folder / f"{name}.json").write_text(
            json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
        )
    lines = [
        "# Сравнение по задачам",
        "",
        "В каждой ячейке указаны секунды, токены, ошибки на скрытых входах и регрессии архивного API. Ссылки ведут на исправления.",
        "",
        "| Задача | Новых входов по правилу | Без Pyxiom | Примеры | Примеры и правила |",
        "|---|---:|---:|---:|---:|",
    ]
    for k in base.CASES:
        group = [r for r in rows if r["case"] == k]
        cells = [
            f"[{r['seconds']:.2f} / {r['total']} / {r['failed_hidden']} / {r['archive_regressions']}]({r['arm']}/{k}.py)"
            for r in group
        ]
        lines.append(f"| {k} | {group[0]['new_domain']} | " + " | ".join(cells) + " |")
    (folder / "triples.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    rows = list(evaluate(folder, sys.argv[2:] or base.CASES))
    if not sys.argv[2:]:
        save(folder, rows)
