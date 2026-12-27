"""Each run invokes a live Codex session and consumes model quota."""
import json
from pathlib import Path
import subprocess
import sys
import time


def run(mode):
    method = {
        "batch": "Use only the configured pyxiom MCP verify_changes tool with just the files array.",
        "mcp": "Use only the configured pyxiom MCP verify_changes tool with just the file argument.",
        "cli": "Use only the shell command target/release/pyxiom prove FILE with default JSON output.",
        "text": "Use only the shell command target/release/pyxiom prove FILE --format text.",
    }["mcp" if mode == "old" else mode]
    prompt = f"""Pyxiom tool benchmark. {method}
Check examples/correct.py, examples/rounding.py, examples/branches.py in this order.
Make exactly one separate call per file. No other tools, no file changes.
Exit code 1 for a disproved property is expected. Return only the three exact Pyxiom statuses in order."""
    if mode == "batch":
        prompt = prompt.replace("one separate call per file", "one call for all three files")
    config = []
    if mode == "old":
        binary = Path("target/pre-batch/pyxiom").resolve(strict=True)
        config = ["-c", f'mcp_servers.pyxiom.command="{binary}"']
    start = time.perf_counter()
    result = subprocess.run(["codex", "exec", *config, "--json", "--ephemeral", "--no-subagents",
                             "--skip-git-repo-check", "--sandbox", "read-only", prompt],
                            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=150)
    elapsed = time.perf_counter() - start
    events = [json.loads(s) for s in result.stdout.splitlines() if s.startswith("{")]
    calls = []
    answer = None
    usage = None
    for event in events:
        if event["type"] == "turn.completed":
            usage = event["usage"]
        if event["type"] != "item.completed":
            continue
        item = event["item"]
        if item["type"] == "mcp_tool_call":
            calls.append([item["server"], item["tool"], item["arguments"], item["status"]])
        elif item["type"] == "command_execution":
            calls.append([item["command"], item["exit_code"]])
        elif item["type"] == "agent_message":
            answer = item["text"]
    if result.returncode or not usage:
        raise RuntimeError((result.returncode, [e.get("message") for e in events if e["type"]=="error"][-1:],result.stderr[-400:]))
    return dict(mode=mode, seconds=round(elapsed,3), usage=usage, calls=calls, answer=answer)


if __name__ == "__main__":
    for mode in sys.argv[1:]:
        print(json.dumps(run(mode),ensure_ascii=False),flush=True)
