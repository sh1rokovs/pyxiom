"""Exercise activation only in a new disposable copy of the sample service."""

import asyncio
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "accelerate"))
import load

CLI = Path("target/release/pyxiom").resolve()


def main():
    if len(sys.argv) < 2 or sys.argv[2:] not in ([], ["--shadow"], ["--rollout"]):
        raise SystemExit("Pass a new benchmark output directory")
    out = load.OUT
    out.mkdir(parents=True)
    service = out / "service"
    service.mkdir()
    for file in load.APP.parent.glob("*.py"):
        shutil.copyfile(file, service / file.name)
    source_app = load.APP
    load.APP = service / "app.py"
    caller = service / "settlement.py"
    original = caller.read_bytes()
    profile, inputs = out / "app.prof", out / "inputs.json"
    subprocess.run([sys.executable, load.APP, "profile", profile, inputs], check=True)
    plan = subprocess.check_output(
        [
            CLI,
            "accelerate",
            service,
            "--top",
            "1",
            "--profile",
            profile,
            "--inputs",
            inputs,
            "--out",
            out / "build",
        ]
    )
    (out / "plan.json").write_bytes(plan)
    item = json.loads(plan)["results"][0]["aggregations"]["accepted"][0]
    if Path(item["file"]) != caller or item["function"] != "settle_rows":
        raise ValueError("Unexpected target")
    approval = item["activation"]
    changes = []

    def change(enable, shadow=False, rollout=False):
        action, flag = ("activate", "--approve") if enable else ("rollback", "--id")
        result = subprocess.check_output(
            [
                CLI,
                action,
                approval["manifest"],
                flag,
                approval["id"],
                *(["--shadow"] if shadow else []),
                *(["--rollout"] if rollout else []),
            ]
        )
        changes.append(json.loads(result))
        if not enable and caller.read_bytes() != original:
            raise ValueError("Rollback changed source bytes")

    def prepare(mode):
        if caller.read_bytes() != original:
            change(False)
        if mode in ("active", "restored", "shadow"):
            change(True, mode == "shadow")
            if mode == "restored":
                change(False)

    try:
        modes = ["loop", "active", "rust", "restored", "auto", "totals"]
        if sys.argv[2:] == ["--rollout"]:
            change(True, rollout=True)
            subprocess.run(
                [sys.executable, Path(__file__).with_name("ramp.py"), out], check=True
            )

            def select(mode):
                load.APP = service / "app.py" if mode == "rollout" else source_app

            asyncio.run(
                load.run(["loop", "auto", "rollout"], shift=1, before_mode=select)
            )
            state = subprocess.check_output(
                [CLI, "rollout-status", approval["manifest"], "--id", approval["id"]]
            )
            (out / "state.json").write_bytes(state)
            if json.loads(state)["reason"]:
                raise RuntimeError(state)
            return
        if sys.argv[2:]:
            modes = ["loop", "active", "shadow"]
        asyncio.run(load.run(modes, shift=2, before_mode=prepare))
    finally:
        prepare("loop")
        (out / "changes.json").write_text(json.dumps(changes, indent=2) + "\n")


if __name__ == "__main__":
    main()
