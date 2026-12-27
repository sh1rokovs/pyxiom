"""Run from the project root inside the benchmark venv."""

import asyncio
import json
import math
from pathlib import Path
import statistics
import sys
import time

import aiohttp
import psutil

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("reports/accelerate")
APP = Path(__file__).parent / "service/app.py"
MODES = ["original", "python", "rust"]
SIZES = (1, 4096)
CONCURRENCY = 8


def oracle(batch, size):
    amounts = [1 + (104729 * i + batch * 61) % 1000003 for i in range(size)]
    fee = sum((a * ((37 * i + batch) % 101) + 50) // 100 for i, a in enumerate(amounts))
    return [sum(amounts) - fee, fee]


async def load(session, port, process, size, seconds):
    expected = [oracle(i, size) for i in range(16)]
    urls = [f"http://127.0.0.1:{port}/settle?batch={i}&size={size}" for i in range(16)]
    parent = psutil.Process(process.pid)

    def cpu():
        t = parent.cpu_times()
        return t.user + t.system

    times: list[float] = []
    rss = [parent.memory_info().rss]

    async def client(index):
        while time.perf_counter() < end:
            t = time.perf_counter()
            async with session.get(urls[index]) as response:
                response.raise_for_status()
                body = await response.json()
                if body != expected[index]:
                    raise ValueError((size, index, body, expected[index]))
            times.append((time.perf_counter() - t) * 1000)
            index = (index + 1) % 16

    async def sample():
        while time.perf_counter() < end:
            rss.append(parent.memory_info().rss)
            await asyncio.sleep(0.05)

    start_cpu = cpu()
    start = time.perf_counter()
    end = start + seconds
    monitor = asyncio.create_task(sample())
    await asyncio.gather(*(client(i) for i in range(CONCURRENCY)))
    duration = time.perf_counter() - start
    used = cpu() - start_cpu
    await monitor
    times.sort()

    def percentile(p):
        return times[math.ceil(p * len(times)) - 1]

    return dict(
        size=size,
        requests=len(times),
        duration=duration,
        rps=len(times) / duration,
        p50=percentile(0.5),
        p95=percentile(0.95),
        p99=percentile(0.99),
        cpu_pct=100 * used / duration,
        cpu_us_per_request=used * 1e6 / len(times),
        peak_rss_mib=max(rss) / 2**20,
    )


async def run(modes=MODES, shift=1, before_mode=None):
    plan = json.loads((OUT / "plan.json").read_text())["results"][0]
    folder = Path(plan["directory"]).resolve()
    assert ("python" not in modes or (folder / "optimized.py").is_file()) and (
        folder / "native/pyxiom_native.so"
    ).is_file()
    rows = []
    for i in range(3):
        offset = i * shift % len(modes)
        for mode in modes[offset:] + modes[:offset]:
            if before_mode:
                before_mode(mode)
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                str(APP),
                mode,
                str(folder),
                stdout=asyncio.subprocess.PIPE,
            )
            try:
                assert proc.stdout is not None
                port = int(await asyncio.wait_for(proc.stdout.readline(), 10))
                await asyncio.sleep(0.15)
                async with aiohttp.ClientSession(
                    timeout=aiohttp.ClientTimeout(total=10)
                ) as session:
                    async def shadow_count():
                        async with session.get(f"http://127.0.0.1:{port}/shadow") as response:
                            response.raise_for_status()
                            state = await response.json()
                            if not state["enabled"] or state["skipped"]:
                                raise RuntimeError(state)
                            return state["matched"]

                    for size in SIZES if i % 2 == 0 else SIZES[::-1]:
                        await load(session, port, proc, size, 0.4)
                        if mode == "shadow":
                            before = await shadow_count()
                        row = await load(session, port, proc, size, 2)
                        if mode == "shadow":
                            row["matched"] = await shadow_count() - before
                            if row["matched"] != row["requests"]:
                                raise RuntimeError("Missing shadow comparisons")
                        rows.append(dict(mode=mode, round=i + 1, **row))
                        print(i + 1, mode, size, round(row["rps"]), flush=True)
            finally:
                if proc.returncode is None:
                    proc.terminate()
                await proc.wait()
    (OUT / "load.json").write_text(json.dumps(rows, indent=2) + "\n")
    summary = []
    for size in SIZES:
        for mode in modes:
            group = [r for r in rows if r["mode"] == mode and r["size"] == size]
            summary.append(
                dict(
                    mode=mode,
                    size=size,
                    requests=sum(r["requests"] for r in group),
                    **{
                        key: round(statistics.median(r[key] for r in group), 3)
                        for key in (
                            "rps",
                            "p50",
                            "p95",
                            "p99",
                            "cpu_pct",
                            "cpu_us_per_request",
                            "peak_rss_mib",
                        )
                    },
                )
            )
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    asyncio.run(run())
