"""Run in a fresh interpreter per compiled module, from the project root."""

import json
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KERNELS = {
    "payment": ROOT / "benches/accelerate/service/payments.py",
    "compound": Path(__file__).with_name("compound.py"),
}


def measure(kernel, directory):
    sys.path.insert(0, str(directory))
    import pyxiom_native as native

    batch = native.split_payment_batch

    def reference(a, r):
        if kernel == "payment":
            f = (a * r + 50) // 100
            return a - f, f
        x = a
        for _ in range(12):
            x -= (x * r + 5000) // 10000
        return x, a - x

    output = []
    for n in [1, 16, 64, 256, 1024, 4096, 16384, 65536, 262144]:
        data = [(1 + (i * 104729) % 1000003, (i * 37) % 101) for i in range(n)]
        expected = [reference(a, r) for a, r in data]
        sums = tuple(map(sum, zip(*expected)))
        for workers in (1, 2, 4):
            assert batch(data, workers=workers) == expected
            assert batch(data, workers=workers, totals=True) == sums
        for totals in (False, True):

            def run(w, loops):
                start = time.perf_counter_ns()
                for _ in range(loops):
                    batch(data, workers=w, totals=totals)
                return (time.perf_counter_ns() - start) / loops

            loops = 1
            while run(1, loops) * loops < 2_000_000:
                loops *= 2
            timings = {w: [] for w in (1, 2, 4)}
            for order in [(1, 2, 4), (2, 4, 1), (4, 1, 2)] * 3:
                for w in order:
                    timings[w].append(run(w, loops))
            medians = {w: statistics.median(v) for w, v in timings.items()}
            output.append(
                dict(
                    kernel=kernel,
                    n=n,
                    totals=totals,
                    loops=loops,
                    median_ns=medians,
                    wins={
                        w: sum(x < y for x, y in zip(timings[w], timings[1]))
                        for w in (2, 4)
                    },
                    samples=timings,
                )
            )
    # Avoid ordinary interpreter handoffs between signalling and return.
    # Check whether a waiting Python thread can run inside the native call.
    ready = threading.Event()
    go = threading.Event()
    ran = threading.Event()

    def probe():
        ready.set()
        go.wait()
        ran.set()

    thread = threading.Thread(target=probe)
    thread.start()
    ready.wait()
    old = sys.getswitchinterval()
    try:
        sys.setswitchinterval(1.0)
        go.set()
        batch(data, workers=1, totals=True)
        progressed = ran.is_set()
    finally:
        sys.setswitchinterval(old)
        thread.join()
    return dict(rows=output, thread_progress=progressed)


def main():
    dest = Path(sys.argv[1])
    dest.mkdir(parents=True, exist_ok=True)
    results = {}
    for key, file in KERNELS.items():
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "native"
            subprocess.run(
                [ROOT / "target/release/pyxiom", "native", file, "--out", folder],
                check=True,
            )
            results[key] = json.loads(
                subprocess.check_output([sys.executable, __file__, key, folder])
            )
            print(key, "thread progress", results[key]["thread_progress"])
            for item in results[key]["rows"]:
                if item["totals"]:
                    t = item["median_ns"]
                    print(
                        item["n"],
                        round(t["1"] / t["2"], 2),
                        round(t["1"] / t["4"], 2),
                        item["wins"],
                        flush=True,
                    )
    (dest / "scaling.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    if len(sys.argv) == 3:
        print(json.dumps(measure(sys.argv[1], sys.argv[2])))
    else:
        main()
