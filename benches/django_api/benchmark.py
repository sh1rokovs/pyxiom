"""Run from the root with uv run --locked python -m benches.django_api.benchmark OUTPUT."""

import argparse
import asyncio
import json
import platform
import statistics
import tempfile
from importlib.metadata import version
from pathlib import Path
from typing import Any

import aiohttp

from benches.accelerate.load import CONCURRENCY, SIZES, load

from .runner import STACKS, build_wrapper, serve

ROUNDS = 6
WARMUP = 0.4
SECONDS = 2
MODES = ("python", "pyxiom")
METRICS = ("rps", "p50", "p95", "p99", "cpu_pct", "cpu_us_per_request", "peak_rss_mib")


def summarize(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for stack in STACKS:
        for mode in MODES:
            for size in SIZES:
                runs = [
                    r for r in rows if (r["stack"], r["mode"], r["size"]) == (stack, mode, size)
                ]
                if len(runs) != ROUNDS:
                    raise RuntimeError("Incomplete series")
                result.append(
                    dict(
                        stack=stack,
                        mode=mode,
                        size=size,
                        requests=sum(r["requests"] for r in runs),
                        **{k: round(statistics.median(r[k] for r in runs), 3) for k in METRICS},
                    )
                )
    return result


async def run(output: Path) -> None:
    output.mkdir(parents=True, exist_ok=False)
    rows: list[dict[str, Any]] = []
    metadata = dict(
        python=platform.python_version(),
        system=platform.system(),
        machine=platform.machine(),
        packages={
            name: version(name)
            for name in (
                "django",
                "djangorestframework",
                "adrf",
                "uvicorn",
                "h11",
                "aiohttp",
                "psutil",
            )
        },
        clients=CONCURRENCY,
        rounds=ROUNDS,
        warmup_s=WARMUP,
        measurement_s=SECONDS,
    )
    with tempfile.TemporaryDirectory() as tmp:
        wrapper = build_wrapper(Path(tmp) / "build")
        for i in range(ROUNDS):
            offset = i % len(STACKS)
            for stack in STACKS[offset:] + STACKS[:offset]:
                for mode in MODES if i % 2 == 0 else MODES[::-1]:
                    target = wrapper if mode == "pyxiom" else None
                    async with (
                        serve(stack, target) as server,
                        aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session,
                    ):
                        for size in SIZES if i % 2 == 0 else SIZES[::-1]:
                            await load(session, server.port, server, size, WARMUP)
                            row = await load(session, server.port, server, size, SECONDS)
                            if row["cpu_pct"] <= 0:
                                raise RuntimeError("Missing server CPU measurement")
                            rows.append(dict(stack=stack, mode=mode, round=i + 1, **row))
                            print(i + 1, stack, mode, size, round(row["rps"]), flush=True)
    for name, data in [("environment", metadata), ("load", rows), ("summary", summarize(rows))]:
        (output / f"{name}.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    asyncio.run(run(parser.parse_args().output))
