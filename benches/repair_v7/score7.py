"""Score unchanged v6 grids and check that final hashes match actual MCP calls."""

import json
import sys
from pathlib import Path
from statistics import median

from experiment7 import inputs, v6
import score6

ARMS = ("control", "baseline", "rules", "git")
old = score6.previous
old.inputs = inputs
old.ARMS = ARMS


def evaluate(folder, cases):
    for row in score6.evaluate(folder, cases):
        arm, k = row["arm"], row["case"]
        trial = old.read(folder / arm / (k + ".json"))
        checks = [
            e
            for e in trial["events"]
            if e[:3] == ["mcp_tool_call", "pyxiom", "compare_behavior"]
        ]
        latest = [
            e
            for e in checks
            if len(e) >= 7
            and e[4] == "completed"
            and e[6] == trial["final_sha256"]
            and e[3].get("base", "HEAD") == "HEAD"
            and "function" not in e[3]
        ]
        row["git_calls"] = len(checks)
        row["git_checked"] = bool(latest)
        row["git_status"] = latest[-1][5] if latest else None
        row["failed_calls"] = sum(
            e[4] == "failed"
            for e in trial["events"]
            if e[:2] == ["mcp_tool_call", "pyxiom"]
        )
        yield row


def summarize(rows):
    groups = {arm: [r for r in rows if r["arm"] == arm] for arm in ARMS}
    result = {}
    for arm, group in groups.items():
        data = old.stats(group)
        for key in (
            "new_domain",
            "domain_errors",
            "unseen_grid",
            "unseen_errors",
            "git_checked",
            "git_calls",
            "failed_calls",
        ):
            data[key] = sum(r[key] for r in group)
        result[arm] = data
    for left, right in [
        ("control", "rules"),
        ("control", "git"),
        ("rules", "git"),
        ("baseline", "git"),
        ("baseline", "rules"),
    ]:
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
    for name, obj in [("grades", rows), ("summary", summarize(rows))]:
        (folder / f"{name}.json").write_text(
            json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
        )
    lines = [
        "# Сравнение по задачам",
        "",
        "В ячейках приведены секунды, токены, ошибки на скрытых входах и регрессии архивного API. Ссылки ведут на исправления.",
        "",
        "| Задача | Без Pyxiom | Без Git-инструмента | Git доступен | Git запрошен | Сравнение итоговой версии в MCP |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for k in v6.base.CASES:
        group = [r for r in rows if r["case"] == k]
        cells = [
            f"[{r['seconds']:.2f} / {r['total']} / {r['failed_hidden']} / {r['archive_regressions']}]({r['arm']}/{k}.py)"
            for r in group
        ]
        lines.append(
            f"| {k} | "
            + " | ".join(cells)
            + f" | [{group[-1]['git_status'] or 'нет'}](git/{k}.json) |"
        )
    (folder / "cases.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    rows = list(evaluate(folder, sys.argv[2:] or v6.base.CASES))
    if not sys.argv[2:]:
        save(folder, rows)
