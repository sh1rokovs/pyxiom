"""Summarize paired, independent holdout timings."""

from cases import OUT
from statistics import median
import json

rows = json.loads((OUT / "measurements.json").read_text())
assert len(rows) == 20
labels = {
    "original": "Исходный Python",
    "control": "Codex",
    "optimized": "Pyxiom",
    "rust": "Rust из CPython",
}
summary = {}
lines = [
    "# Все 20 задач",
    "",
    "В ячейках приведены медианы времени вызова на отдельной выборке, нс. Ускорение вычисляется относительно исходной версии той же задачи.",
    "",
    "| Задача | Python | Codex | Pyxiom | Rust | Ускорение Pyxiom | Ускорение Rust |",
    "|---|---:|---:|---:|---:|---:|---:|",
]
for r in rows:
    k = r["case"]
    ns = r["ns"]
    cells = [f"[{ns[l]:.1f}]({l}/{k}.py)" for l in list(labels)[:3]]
    lines.append(
        f"| [{k}](optimized/{k}.json) | "
        + " | ".join(cells)
        + f" | {ns['rust']:.1f} | {ns['original'] / ns['optimized']:.2f}× | {ns['original'] / ns['rust']:.2f}× |"
    )
for label in labels:
    ratios = [r["ns"]["original"] / r["ns"][label] for r in rows]
    summary[label] = dict(
        median_ns=median(r["ns"][label] for r in rows),
        median_speedup=median(ratios),
        at_least_3pct_faster=sum(x >= 1 / 0.97 for x in ratios),
        more_than_3pct_slower=sum(x < 1 / 1.03 for x in ratios),
        errors=sum(r["errors"][label] for r in rows),
        median_python_peak=median(r["peak_python_bytes"][label] for r in rows),
    )
for key in (
    "tokens",
    "codex_seconds",
    "optimization_seconds",
    "build_seconds",
    "points",
    "fallback_calls",
):
    summary[key] = sum(r[key] for r in rows)
(OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
(OUT / "cases.md").write_text("\n".join(lines) + "\n")
