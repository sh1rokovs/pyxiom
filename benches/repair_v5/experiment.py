"""Three counterbalanced conditions. Reuses repair_v3 tickets and repair_v4 answers."""

import argparse
import itertools
import json
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fixtures import fixture_dir, ARMS, TEST, base, digest

ORDERS = list(itertools.permutations(ARMS))
EXTRA = "Также вызови MCP pyxiom.verify_changes с file=payments.py для итоговой правки и учти результат. Уточнения относятся к split_payment. Выведи общее правило без подгонки под примеры."


def inputs(dest, k, arm):
    fixture = fixture_dir(dest) / k
    manifest = json.loads((dest / "manifest.json").read_text())[k]
    for name, expected in manifest["files"].items():
        assert digest((fixture / name).read_bytes()) == expected
    initial = (base.HERE / "cases" / f"{k}.py").read_bytes()
    assert digest(initial) == manifest["original"]
    tests = (
        "import unittest\nfrom payments import split_payment\n\n"
        "class Tests(unittest.TestCase):\n    def test_examples(self):\n"
    )
    for a, r, expected in base.CASES[k]["examples"]:
        tests += (
            f"        self.assertEqual(split_payment({a}, {r}), {tuple(expected)})\n"
        )
    files = {"payments.py": initial, "test_public.py": tests.encode()}
    extra = "" if arm == "control" else EXTRA
    prompt = base.PROMPT
    if arm == "text" and manifest["count"]:
        extra += " Подтверждённые примеры (сумма, ставка) → (выплата, комиссия): "
        for item in json.loads((fixture / "answers.json").read_text()):
            extra += f"({item['input']['amount']}, {item['input']['rate']}) → {tuple(item['answer'])}. "
    if arm == "saved" and manifest["count"]:
        files["payments.py"] = (fixture / "payments.py").read_bytes()
        files[TEST] = (fixture / TEST).read_bytes()
        prompt = prompt.replace(
            "и test_public.py", f", test_public.py и {TEST}"
        ).replace("payments.py ,", "payments.py,")
        extra += " Подтверждённые примеры сохранены в #@ ensures pyxiom_answer_* и регрессионных тестах."
    return files, prompt.format(rule=base.CASES[k]["rule"], extra=extra)


def trial(dest, k, arm):
    tag = dest / arm / k
    if tag.with_suffix(".json").exists():
        raise FileExistsError(tag)
    files, prompt = inputs(dest, k, arm)
    with tempfile.TemporaryDirectory(dir="/private/tmp", prefix="repair-") as tmp:
        work = Path(tmp)
        for name, data in files.items():
            (work / name).write_bytes(data)
        base.git(work, "init", "-q")
        base.git(work, "add", *files)
        base.git(work, "commit", "-qm", "Initial payment module")
        cmd = [
            "codex",
            "exec",
            "--json",
            "--ephemeral",
            "--no-subagents",
            "--ignore-user-config",
            "--sandbox",
            "workspace-write",
            "-m",
            base.MODEL,
            "-c",
            'model_reasoning_effort="medium"',
        ]
        if arm != "control":
            cmd += [
                "-c",
                f'mcp_servers.pyxiom.command="{base.BIN}"',
                "-c",
                f'mcp_servers.pyxiom.args=["mcp","--root","{work}"]',
            ]
        print("START", k, arm, flush=True)
        start = time.monotonic()
        try:
            proc = subprocess.run(
                cmd + [prompt],
                cwd=work,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=base.LIMIT,
                check=False,
            )
            output = proc.stdout
            status = "completed" if proc.returncode == 0 else "error"
        except subprocess.TimeoutExpired as exc:
            output = (exc.stdout or b"").decode(errors="replace")
            status = "timeout"
        seconds = round(time.monotonic() - start, 3)
        row = dict(
            case=k,
            arm=arm,
            model=base.MODEL,
            limit=base.LIMIT,
            seconds=seconds,
            status=status,
            source_sha256=digest(files["payments.py"]),
            usage=None,
            events=[],
            errors=[],
        )
        for line in output.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("type") == "turn.completed":
                row["usage"] = event["usage"]
            if event.get("type") == "error":
                row["errors"].append(event.get("message", "")[:180])
            if event.get("type") != "item.completed":
                continue
            item = event["item"]
            kind = item["type"]
            if kind == "mcp_tool_call":
                detail = [
                    kind,
                    item["server"],
                    item["tool"],
                    item.get("arguments"),
                    item["status"],
                ]
                try:
                    result = json.loads(item["result"]["content"][0]["text"])
                    detail.extend([result.get("status"), result.get("revision")])
                except (KeyError, TypeError, ValueError, IndexError):
                    pass
            elif kind == "command_execution":
                detail = [
                    kind,
                    item.get("exit_code"),
                    "unittest" in item.get("command", ""),
                ]
            elif kind == "file_change":
                detail = [kind, item.get("status")]
            else:
                continue
            row["events"].append(detail)
        row["changed_tests"] = []
        for name, expected in files.items():
            path = work / name
            if name == "payments.py":
                if path.is_file() and not path.is_symlink():
                    shutil.copyfile(path, tag.with_suffix(".py"))
                    row["final_sha256"] = digest(path.read_bytes())
            elif (
                path.is_symlink() or not path.is_file() or path.read_bytes() != expected
            ):
                row["changed_tests"].append(name)
                if path.is_file() and not path.is_symlink():
                    shutil.copyfile(path, tag.with_name(k + "-" + name + ".txt"))
        row["tests_unchanged"] = not row["changed_tests"]
        tag.with_suffix(".json").write_text(json.dumps(row, indent=2) + "\n")
        print(k, arm, status, seconds, row["errors"], flush=True)


def triple(k):
    for arm in ORDERS[(int(k) - 1) % 6]:
        trial(args.out, k, arm)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    for arm in ARMS:
        (args.out / arm).mkdir(exist_ok=False)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(triple, base.CASES))
