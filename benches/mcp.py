"""Compare local CLI and stdio MCP. Run with tiktoken from the project root."""
import json
import os
import random
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

from cli import CASES
from server import exchange, elapsed

BINARY = "target/release/pyxiom"


class Client:
    def __init__(self, process):
        self.process = process
        self.seq = 0
        self.rpc("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                "clientInfo": {"name": "bench", "version": "1"}})
        process.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        process.stdin.flush()
        self.tools = self.rpc("tools/list", {})["tools"]

    def rpc(self, method, params):
        self.seq += 1
        request = dict(jsonrpc="2.0", id=self.seq, method=method, params=params)
        response = json.loads(exchange(self.process, json.dumps(request)))
        if response["id"] != self.seq or "error" in response:
            raise RuntimeError(response)
        return response["result"]

    def call(self, name, **arguments):
        result = self.rpc("tools/call", {"name": name, "arguments": arguments})
        if result["isError"]:
            raise RuntimeError(result)
        return result["content"][0]["text"]


@contextmanager
def session(binary=BINARY, root="."):
    with subprocess.Popen([binary, "mcp", "--root", str(root)], text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        try:
            yield Client(proc)
        finally:
            proc.stdin.close()
            proc.wait(timeout=5)


def measure(client, mode, file, failure):
    start = time.perf_counter_ns()
    if mode.startswith("cli"):
        command = [BINARY, "prove", file, "--format", mode.split("_")[1]]
        proc = subprocess.run(command, capture_output=True, text=True, timeout=10)
        text = proc.stdout
        ms = elapsed(start)
        if proc.returncode != int(bool(failure)):
            raise RuntimeError(proc.stderr)
    else:
        if mode == "cold":
            with session() as child:
                text = child.call("verify_changes", file=file)
                ms = elapsed(start)
        else:
            options = {"full": True} if mode == "full" else {}
            text = client.call("verify_changes", file=file, **options)
            ms = elapsed(start)
        report = json.loads(text)
        if bool(report["cached"]) != (mode == "hit"):
            raise RuntimeError(report)
    expected = "DISPROVED" if failure else "PROVED"
    status = text.splitlines()[0].split()[-1] if mode == "cli_text" else json.loads(text)["status"]
    if status != expected or (failure and failure not in text):
        raise RuntimeError(text)
    return ms, text


def main():
    os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(Path("target/tiktoken").resolve()))
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
    rng = random.Random(42)
    modes = ["cli_json", "cli_text", "cold", "full", "hit"]
    results = {}
    with session() as client:
        schema = json.dumps(client.tools, separators=(",", ":"))
        for name, failure in CASES.items():
            file = f"examples/{name}.py"
            client.call("verify_changes", file=file)
            rows = {m: dict(ms=[], tokens=[]) for m in modes}
            for i in range(-3, 31):
                for mode in rng.sample(modes, len(modes)):
                    ms, text = measure(client, mode, file, failure)
                    if i >= 0:
                        rows[mode]["ms"].append(ms)
                        rows[mode]["tokens"].append(len(enc.encode_ordinary(text)))
            results[name] = rows
    print(json.dumps(dict(encoding=enc.name, schema_tokens=len(enc.encode_ordinary(schema)),
                          warmups=3, runs=31, cases=results), indent=2))


if __name__ == "__main__":
    main()
