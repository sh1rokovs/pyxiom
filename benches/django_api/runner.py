"""Prepare the same settlement kernel and isolated HTTP servers for CI and benchmarks."""

import asyncio
import json
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from socket import socket
from threading import Thread
from typing import Any, NamedTuple

import uvicorn

ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "benches/accelerate/service"
STACKS = ("async-drf", "sync-drf", "django")


def build_wrapper(output: Path) -> Path:
    cli = ROOT / ("target/debug/pyxiom.exe" if os.name == "nt" else "target/debug/pyxiom")
    env = dict(os.environ, PYXIOM_PYTHON=sys.executable)
    report = json.loads(
        subprocess.check_output(
            [cli, "accelerate", SERVICE, "--out", output],
            env=env,
        )
    )
    result = next(r for r in report["results"] if r["function"] == "split_payment")
    loop = next(r for r in result["aggregations"]["accepted"] if r["function"] == "settle_rows")
    if loop["reduction"] != "EQUIVALENT":
        raise RuntimeError("Missing proof for the settlement loop")
    return Path(loop["output"]).resolve(strict=True)


class Server(NamedTuple):
    pid: int
    port: int


@asynccontextmanager
async def serve(
    stack: str,
    wrapper: Path | None,
    *,
    module: str = "benches.django_api.server",
    env: dict[str, str] | None = None,
) -> AsyncIterator[Server]:
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        module,
        stack,
        *([str(wrapper)] if wrapper else []),
        cwd=ROOT,
        env=env,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        assert proc.stdout is not None
        ready = await asyncio.wait_for(proc.stdout.readline(), timeout=30)
        if not ready:
            raise RuntimeError(f"{stack} failed to start (exit {await proc.wait()})")
        # Windows virtual environments can launch the interpreter through a shim.
        pid, port = ready.split()
        yield Server(int(pid), int(port))
    finally:
        # Close the interpreter before removing its mapped .pyd on Windows.
        if proc.stdin is not None:
            proc.stdin.close()
        try:
            await asyncio.wait_for(proc.wait(), timeout=5)
        except TimeoutError:
            proc.kill()
            await proc.wait()


class LocalServer(uvicorn.Server):
    async def startup(self, sockets: list[socket] | None = None) -> None:
        await super().startup(sockets)
        if self.started:
            print(os.getpid(), self.servers[0].sockets[0].getsockname()[1], flush=True)


def run_local(app: Any) -> None:
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=0,
        access_log=False,
        log_level="error",
        loop="asyncio",
        http="h11",
        lifespan="off",
    )
    server = LocalServer(config)

    def stop_on_eof() -> None:
        os.read(0, 1)
        server.should_exit = True

    Thread(target=stop_on_eof, daemon=True).start()
    server.run()
