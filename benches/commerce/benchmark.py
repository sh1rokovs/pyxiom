"""Run with uv run --locked --group commerce python -m benches.commerce.benchmark OUTPUT."""

import argparse
import asyncio
import json
import math
import platform
import tempfile
from importlib.metadata import version
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import Any

import aiohttp

from benches.django_api.runner import STACKS, build_wrapper

from .database import PROJECTS, cluster
from .workload import Shop

CLIENTS, ROUNDS = 8, 4
WARMUP, SECONDS = 0.4, 2
SIZES = (1, 4096)
MODES = ("python", "pyxiom")
METRICS = ("rps", "p50", "p95", "p99")


async def measure(
    client: aiohttp.ClientSession, shop: Shop, port: int, size: int, seconds: float
) -> dict[str, Any]:
    expected = [shop.expected(i, size) for i in range(len(shop.users))]
    urls = [f"http://127.0.0.1:{port}{u.url}?limit={size}" for u in shop.users]
    times: list[float] = []

    async def worker(i: int) -> None:
        while perf_counter() < deadline:
            user = i % len(shop.users)
            start = perf_counter()
            async with client.get(
                urls[user], headers=shop.users[user].headers, allow_redirects=False
            ) as response:
                if response.status != 200 or await response.json() != expected[user]:
                    raise RuntimeError(
                        f"Incorrect statement for user {user}, status {response.status}"
                    )
            times.append(1000 * (perf_counter() - start))
            i += 1

    begin = perf_counter()
    deadline = begin + seconds
    await asyncio.gather(*(worker(i) for i in range(CLIENTS)))
    duration = perf_counter() - begin
    times.sort()
    return dict(
        size=size,
        requests=len(times),
        duration=duration,
        rps=len(times) / duration,
        **{f"p{p}": times[math.ceil(p * len(times) / 100) - 1] for p in (50, 95, 99)},
    )


def summarize(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    summary = []
    for project in PROJECTS:
        for stack in STACKS:
            for size in SIZES:
                for mode in MODES:
                    key = dict(project=project, stack=stack, size=size, mode=mode)
                    group = [r for r in rows if key.items() <= r.items()]
                    if sorted(r["round"] for r in group) != list(range(1, ROUNDS + 1)):
                        raise ValueError(f"Incomplete series {key}")
                    summary.append(
                        dict(
                            **key,
                            requests=sum(r["requests"] for r in group),
                            **{k: round(median(r[k] for r in group), 3) for k in METRICS},
                        )
                    )
    return summary


async def run(output: Path) -> None:
    output.mkdir(parents=True, exist_ok=False)
    rows: list[dict[str, Any]] = []
    with cluster() as env, tempfile.TemporaryDirectory() as tmp:
        wrapper = build_wrapper(Path(tmp) / "build")
        environment = dict(
            postgresql=env["PYXIOM_DB_VERSION"],
            python=platform.python_version(),
            system=platform.system(),
            machine=platform.machine(),
            packages={
                name: version(name)
                for name in (
                    "django",
                    "django-oscar",
                    "django-salesman",
                    "djangorestframework",
                    "adrf",
                    "uvicorn",
                    "psycopg",
                    "psycopg-pool",
                    "aiohttp",
                )
            },
            clients=CLIENTS,
            rounds=ROUNDS,
            warmup_s=WARMUP,
            measurement_s=SECONDS,
        )
        for project in PROJECTS:
            shop = Shop(env, project)
            for stack in STACKS:
                async with (
                    shop.server(stack, None) as python,
                    shop.server(stack, wrapper) as native,
                    aiohttp.ClientSession(
                        cookie_jar=aiohttp.DummyCookieJar(), timeout=aiohttp.ClientTimeout(total=15)
                    ) as client,
                ):
                    for i in range(ROUNDS):
                        for size in SIZES if i < ROUNDS // 2 else SIZES[::-1]:
                            for mode in MODES if i % 2 == 0 else MODES[::-1]:
                                port = python.port if mode == "python" else native.port
                                await measure(client, shop, port, size, WARMUP)
                                row = await measure(client, shop, port, size, SECONDS)
                                rows.append(
                                    dict(
                                        project=project, stack=stack, mode=mode, round=i + 1, **row
                                    )
                                )
                                print(
                                    project, stack, i + 1, size, mode, round(row["rps"]), flush=True
                                )
    for name, result in [
        ("environment", environment),
        ("load", rows),
        ("summary", summarize(rows)),
    ]:
        (output / f"{name}.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    asyncio.run(run(parser.parse_args().output))
