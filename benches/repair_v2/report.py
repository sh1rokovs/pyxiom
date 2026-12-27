"""Build paired metrics from captured Codex usage and independent grades."""

import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import median


def read(path):
    return json.loads(path.read_text())


def collect(folder, grades):
    rows = []
    for g in grades:
        tag = f"{g['case']}-{g['arm']}"
        trial = read(folder / (tag + ".json"))
        assert trial["status"] == "completed" and trial["usage"] is not None
        calls = [e for e in trial["events"] if e[:2] == ["mcp_tool_call", "pyxiom"]]
        if g["arm"] == "control":
            assert not calls
        final = {
            e[2]: e[5]
            for e in calls
            if len(e) >= 7
            and e[4] == "completed"
            and e[6] == trial["final_sha256"]
            and e[3].get("function", "split_payment") == "split_payment"
        }
        u = trial["usage"]
        rows.append(
            dict(
                **g,
                seconds=trial["seconds"],
                tool_calls=len(calls),
                checks=final,
                unittest=["command_execution", 0, True] in trial["events"],
                input=u["input_tokens"],
                cached=u["cached_input_tokens"],
                uncached=u["input_tokens"] - u["cached_input_tokens"],
                output=u["output_tokens"],
                total=u["input_tokens"] + u["output_tokens"],
            )
        )
    return rows


def stats(data):
    result = {
        k: round(sum(r[k] for r in data), 3)
        for k in (
            "solved",
            "hidden",
            "initial_failures",
            "failed_hidden",
            "failed_public",
            "regressions",
            "seconds",
            "input",
            "cached",
            "uncached",
            "output",
            "total",
            "tool_calls",
            "unittest",
        )
    }
    result["missed"] = sum(len(r["missed"]) for r in data)
    result["median"] = round(median(r["seconds"] for r in data), 4)
    result["both_on_final"] = sum(
        {"verify_changes", "test_contracts"} <= r["checks"].keys() for r in data
    )
    for key in ["verify_changes", "test_contracts"]:
        result[key] = Counter(r["checks"].get(key, "absent") for r in data)
    result["before"] = Counter(r["before"]["proof"] for r in data)
    result["after"] = Counter(r["after"]["proof"] for r in data)
    result["audit"] = Counter(r["after"]["status"] for r in data)
    result["mutations"] = {
        k: sum(r["after"].get(k, 0) for r in data)
        for k in ["killed", "survived", "equivalent", "skipped", "unresolved"]
    }
    result["with_survivors"] = sum(r["after"].get("survived", 0) > 0 for r in data)
    return result


def report(folder):
    rows = collect(folder, read(folder / "grades.json"))
    a, b = rows[::2], rows[1::2]
    assert len(a) == len(b) == 20
    summary = {"control": stats(a), "mcp": stats(b)}
    summary["mcp_lower"] = {
        k: sum(y[k] < x[k] for x, y in zip(a, b))
        for k in ["seconds", "total", "uncached", "output"]
    }
    summary["delta_percent"] = {
        k: round(100 * (summary["mcp"][k] / summary["control"][k] - 1), 2)
        for k in ["seconds", "median", "input", "cached", "uncached", "output", "total"]
    }
    lines = [
        "| Задача | Входы | Время, с | Ввод без кеша | Вывод | Пропуски | Выжило мутантов |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for x, y in zip(a, b):
        k = x["case"]
        assert x["arm"] == "control" and y["arm"] == "mcp" and k == y["case"]
        lines.append(
            f"| [{k} {x['title']}](../../benches/repair_v2/cases/{k}.py) | {x['hidden']} | "
            f"[{x['seconds']:.2f}]({k}-control.py) / [{y['seconds']:.2f}]({k}-mcp.py) | "
            f"{x['uncached']} / {y['uncached']} | {x['output']} / {y['output']} | "
            f"{len(x['missed'])} / {len(y['missed'])} | {x['after'].get('survived', '—')} / {y['after'].get('survived', '—')} |"
        )
    (folder / "pairs.md").write_text(
        "# Результаты по задачам\n\nВ каждой паре сначала контроль, затем Pyxiom. Время ведёт на исправление. Количество скрытых входов дано на одну группу. Число выживших получено при отдельном анализе итогового файла. При INCOMPLETE это нижняя граница.\n\n"
        + "\n".join(lines)
        + "\n"
    )
    text = json.dumps(summary, indent=2, ensure_ascii=False)
    (folder / "summary.json").write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    report(parser.parse_args().folder)
