"""Run with the release binaries before and after adding verify_changes(files=...)."""
import argparse
import json
import os
import random
import subprocess
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

from mcp import BINARY, session
from cli import CASES
from server import elapsed

MIXED = ["examples/correct.py", "examples/rounding.py", "examples/branches.py"]
SUCCESS = ["examples/correct.py", "benches/tiered.py", "examples/branches.py"]


def measure(client, mode, files, full):
    options = {"full": True} if full else {}
    start = time.perf_counter_ns()
    if mode == "files":
        texts = [client.call("verify_changes", files=files, **options)]
    elif mode == "git":
        texts = [client.call("verify_changes", **options)]
    else:
        texts = [client.call("verify_changes", file=f, **options) for f in files]
    duration = elapsed(start)
    responses = list(map(json.loads, texts))
    expected = {f: ("DISPROVED" if CASES.get(Path(f).stem) else "PROVED") for f in files}
    hits = 0 if full else len(files)
    if mode in ("files", "git"):
        result = responses[0]
        issues = result.get("issues", {})
        actual = {f: issues[f]["status"] if f in issues else "PROVED" for f in files}
        if (result["files"] != len(files) or result["cached"] != hits
                or result["status"] != ("FAILED" if issues else "PROVED")
                or set(issues) - set(files)):
            raise RuntimeError(result)
    else:
        actual = {f: r["status"] for f, r in zip(files, responses)}
        if sum(bool(r["cached"]) for r in responses) != hits:
            raise RuntimeError(responses)
    if actual != expected or any(CASES.get(Path(f).stem) not in "".join(texts)
                                 for f in files if expected[f] == "DISPROVED"):
        raise RuntimeError(responses)
    return duration, texts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", default="target/pre-batch/pyxiom")
    args = parser.parse_args()
    os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(Path("target/tiktoken").resolve()))
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
    rng = random.Random(42)
    data = dict(encoding=enc.name, runs=31, warmups=3, cases={})
    with ExitStack() as stack:
        old = stack.enter_context(session(args.baseline))
        new = stack.enter_context(session(BINARY))
        for name, client in (("old", old), ("new", new)):
            data[name + "_schema_tokens"] = len(enc.encode_ordinary(json.dumps(
                client.tools, separators=(",", ":"))))
        suite = [f"examples/{name}.py" for name in CASES]
        for case, files in (("mixed", MIXED), ("success", SUCCESS), ("suite", suite)):
            root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            for file in files:
                dest = root / file
                dest.parent.mkdir(exist_ok=True)
                dest.write_bytes(Path(file).read_bytes())
            # A commit makes the comparison against HEAD identical to a normal working tree.
            subprocess.run(["git", "-C", str(root), "-c", "user.name=Bench", "-c",
                            "user.email=bench@example.invalid", "-c", "core.hooksPath=/dev/null",
                            "-c", "commit.gpgsign=false", "commit", "-qm", "empty", "--allow-empty"],
                           check=True)
            git = stack.enter_context(session(BINARY, root))
            clients = {"old": old, "single": new, "files": new, "git": git}
            keys = [(mode, full) for mode in clients for full in (True, False)]
            rows = data["cases"][case] = {}
            for mode, client in clients.items():
                measure(client, mode, files, True)
            for i in range(-3, 31):
                rng.shuffle(keys)
                for mode, full in keys:
                    duration, texts = measure(clients[mode], mode, files, full)
                    if i >= 0:
                        key = mode + ("_full" if full else "_hit")
                        row = rows.setdefault(key, dict(ms=[], tokens=[]))
                        row["ms"].append(duration)
                        row["tokens"].append(sum(len(enc.encode_ordinary(t)) for t in texts))
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()
