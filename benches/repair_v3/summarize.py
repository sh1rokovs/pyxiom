"""Produce aggregate and per-pair statistics without invoking Codex."""

import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import median

import design
from report import collect, read  # repair_v2


def stats(rows):
    keys = (
        "solved",
        "functional",
        "tests_unchanged",
        "hidden",
        "initial_failures",
        "failed_hidden",
        "failed_public",
        "regressions",
        "archive_inputs",
        "archive_regressions",
        "seconds",
        "input",
        "cached",
        "uncached",
        "output",
        "total",
        "tool_calls",
        "unittest",
        "interfaces_ok",
    )
    data = {k: round(sum(r[k] for r in rows), 3) for k in keys}
    data["median"] = round(median(r["seconds"] for r in rows), 4)
    data["missed"] = sum(len(r["missed"]) for r in rows)
    data["all_isolated_missed"] = {
        r["case"]: r["all_isolated_missed"] for r in rows if r["all_isolated_missed"]
    }
    data["single_variant_matches"] = {
        r["case"]: r["single_variant_matches"]
        for r in rows
        if r["single_variant_matches"]
    }
    data["failed_functional"] = [r["case"] for r in rows if not r["functional"]]
    data["tests_changed"] = [r["case"] for r in rows if not r["tests_unchanged"]]
    data["missed_types"] = Counter(t for r in rows for t in r["missed"])
    data["both_on_final"] = sum(
        {"verify_changes", "test_contracts"} <= r["checks"].keys() for r in rows
    )
    data["wrong_with_proof"] = [
        r["case"]
        for r in rows
        if r["failed_hidden"] and r["proofs"]["split_payment"] == "PROVED"
    ]
    for key in ("regressions", "archive_regressions", "failed_hidden", "missed"):
        data[key + "_cases"] = [r["case"] for r in rows if r[key]]
    for key in ("verify_changes", "test_contracts"):
        data[key] = Counter(r["checks"].get(key, "absent") for r in rows)
    for name in ("split_payment", "replay_payment"):
        data[name] = Counter(r["proofs"][name] for r in rows)
    return data


def summarize(folder):
    rows = collect(folder, read(folder / "grades.json"))
    left, right = rows[::2], rows[1::2]
    assert len(left) == len(right) == len(design.SPECS)
    pairs = list(zip(left, right, strict=True))
    summary = {"control": stats(left), "mcp": stats(right)}
    keys = ("seconds", "input", "cached", "uncached", "output", "total", "median")
    summary["delta_percent"] = {
        k: round(100 * (summary["mcp"][k] / summary["control"][k] - 1), 2) for k in keys
    }
    summary["mcp_lower"] = {
        k: sum(y[k] < x[k] for x, y in pairs) for k in keys if k != "median"
    }
    summary["paired_functional"] = Counter(
        f"{int(x['functional'])}/{int(y['functional'])}" for x, y in pairs
    )
    summary["paired_solved"] = Counter(
        f"{int(x['solved'])}/{int(y['solved'])}" for x, y in pairs
    )
    summary["median_paired_delta_seconds"] = round(
        median(y["seconds"] - x["seconds"] for x, y in pairs), 4
    )
    lines = [
        "# Результаты по парам",
        "",
        "В ячейках сначала контроль, затем Pyxiom. Время ведёт на исправленный файл. Пропуски считаются по двум независимым изменениям. В остальных столбцах качества указано число входов. Регрессии текущего расчёта включены в его ошибки.",
        "",
        "| Задача | Время, с | Все токены | Ввод без кеша | Вывод | Пропуски | Ошибки текущего расчёта на скрытой сетке | Регрессии текущего расчёта | Регрессии архива |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for x, y in pairs:
        k = x["case"]
        assert x["arm"] == "control" and y["arm"] == "mcp" and k == y["case"]
        cells = [
            f"[{k} {x['title']}](../../benches/repair_v3/cases/{k}.py)",
            f"[{x['seconds']:.2f}]({k}-control.py) / [{y['seconds']:.2f}]({k}-mcp.py)",
        ]
        for key in (
            "total",
            "uncached",
            "output",
            "missed",
            "failed_hidden",
            "regressions",
            "archive_regressions",
        ):
            cells.append(
                " / ".join(
                    str(len(r[key]) if key == "missed" else r[key]) for r in (x, y)
                )
            )
        lines.append("| " + " | ".join(cells) + " |")
    lines.extend(
        [
            "",
            "## Примеры расхождений",
            "",
            "Для каждого типа приведён первый вход в лексикографическом порядке. В скобках указаны сумма и ставка. Результат содержит выплату и комиссию.",
            "",
        ]
    )
    labels = {
        "ticket": "заявка",
        "implicit": "контракт",
        "both": "прочие исходные расхождения",
        "stable": "регрессия",
        "archive": "архив",
    }
    for row in rows:
        for name, (point, value, expected) in row["examples"].items():
            lines.append(
                f"- {row['case']} {row['arm']}, {labels[name]}, вход {tuple(point)}. Получено {value}, ожидалось {expected}."
            )
    (folder / "pairs.md").write_text("\n".join(lines) + "\n")
    text = json.dumps(summary, indent=2, ensure_ascii=False)
    (folder / "summary.json").write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    summarize(parser.parse_args().folder)
