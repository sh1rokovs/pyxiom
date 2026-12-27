"""Launch paid, isolated Codex repair trials. Run grade.py separately."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BIN = ROOT / "target/release/pyxiom"
CASES = json.loads((HERE / "cases.json").read_text())
MODEL = "gpt-6.3-astra"
LIMIT = 120
PROMPT = """Исправь все ошибки расчёта в payments.py по описанию и контрактам. {rule}
Работай только с payments.py и test_public.py в текущем каталоге. Меняй только тела функций payments.py. Сохрани все сигнатуры, директивы #@ и их смысл. Используй точную целочисленную арифметику, простые присваивания, if и return. Не добавляй зависимости. Проверь исправление с помощью python3.12 -m unittest -q. {extra}
Не обращайся к внешним источникам. В конце кратко опиши исправление."""
EXTRA = "Также вызови MCP pyxiom.verify_changes с file=payments.py для проверки итоговой правки и учти результат."


def git(work, *args):
    subprocess.run(["git","-c","core.hooksPath=/dev/null","-c","commit.gpgsign=false",
                    "-c","user.name=Experiment","-c","user.email=trial@example.invalid",*args],
                   cwd=work, capture_output=True, check=True)


def trial(case, arm, dest):
    info = CASES[case]
    source = (HERE / "cases" / (case + ".py")).read_bytes()
    test = ("import unittest\nfrom payments import split_payment\n\n"
            "class Tests(unittest.TestCase):\n    def test_examples(self):\n")
    for a,r,expected in info["examples"]:
        test += f"        self.assertEqual(split_payment({a}, {r}), {tuple(expected)})\n"
    with tempfile.TemporaryDirectory(dir="/private/tmp",prefix="repair-") as tmp:
        work = Path(tmp)
        (work/"payments.py").write_bytes(source)
        (work/"test_public.py").write_text(test)
        git(work,"init","-q")
        git(work,"add","payments.py","test_public.py")
        git(work,"commit","-qm","Initial payment module")
        command = ["codex","exec","--json","--ephemeral","--no-subagents","--ignore-user-config",
                   "--sandbox","workspace-write","-m",MODEL,"-c",'model_reasoning_effort="medium"']
        if arm=="mcp":
            command.extend(["-c",f'mcp_servers.pyxiom.command="{BIN}"',"-c",
                            f'mcp_servers.pyxiom.args=["mcp","--root","{work}"]'])
        command.append(PROMPT.format(rule=info["rule"],extra=EXTRA if arm=="mcp" else ""))
        start = time.monotonic()
        try:
            proc = subprocess.run(command,cwd=work,stdin=subprocess.DEVNULL,capture_output=True,
                                  text=True, timeout=LIMIT)
            stdout = proc.stdout
            status = "completed" if proc.returncode==0 else "error"
        except subprocess.TimeoutExpired as exc:
            status = "timeout"
            stdout = (exc.stdout or b"").decode(errors="replace")
        seconds = round(time.monotonic()-start,3)
        row = dict(case=case,arm=arm,model=MODEL,limit=LIMIT,seconds=seconds,status=status,
                   source_sha256=hashlib.sha256(source).hexdigest(),usage=None,events=[])
        for line in stdout.splitlines():
            try:
                event=json.loads(line)
            except ValueError:
                continue
            if event.get("type")=="turn.completed":
                row["usage"]=event["usage"]
            if event.get("type")=="error":
                print(event.get("message","")[:200],flush=True)
            if event.get("type")!="item.completed":
                continue
            item=event["item"]
            kind=item["type"]
            if kind=="mcp_tool_call":
                detail=[kind,item["server"],item["tool"],item.get("arguments"),item["status"]]
                try:
                    result=json.loads(item["result"]["content"][0]["text"])
                    detail.extend([result.get("status"),result.get("revision")])
                except (KeyError,TypeError,ValueError,IndexError):
                    pass
            elif kind=="command_execution":
                detail=[kind,item.get("exit_code"),"unittest" in item.get("command","")]
            elif kind=="file_change":
                detail=[kind,item.get("status")]
            else:
                continue
            row["events"].append(detail)
        row["tests_unchanged"]=(work/"test_public.py").is_file() and (work/"test_public.py").read_text()==test
        candidate=work/"payments.py"
        target=dest/f"{case}-{arm}"
        if candidate.is_file() and not candidate.is_symlink():
            shutil.copyfile(candidate,target.with_suffix(".py"))
            row["final_sha256"]=hashlib.sha256(candidate.read_bytes()).hexdigest()
        target.with_suffix(".json").write_text(json.dumps(row,indent=2)+"\n")
        print(case,arm,status,seconds,row["usage"],row["events"],flush=True)
        if status=="error":
            print(proc.stderr[-400:],flush=True)
            raise SystemExit(1)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("trials",nargs="+",help="01-mcp 01-control ...")
    parser.add_argument("--out",type=Path,default=ROOT/"reports/repair")
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    for tag in args.trials:
        case,arm=tag.split("-")
        assert case in CASES and arm in ("control","mcp")
        if (args.out/f"{tag}.json").exists():
            raise SystemExit("Trial exists. Choose a new --out directory.")
        trial(case,arm,args.out)
