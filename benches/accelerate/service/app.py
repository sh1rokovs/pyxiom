"""Local FastAPI pilot. Batch data is already in memory, as after a read."""

import cProfile
import json
import sys
from pathlib import Path

from fastapi import FastAPI, Query
import payments

app = FastAPI()
split = payments.split_payment
aggregate_fn = None
batch_fn = None
workers = 1
totals = False
DATA = [
    [
        (1 + (104729 * i + seed * 61) % 1000003, (37 * i + seed) % 101)
        for i in range(4096)
    ]
    for seed in range(16)
]


@app.get("/settle")
async def settle(batch: int = Query(ge=0, lt=16), size: int = Query(ge=1, le=4096)):
    return calculate(batch, size)


def calculate(batch, size):
    payout = fee = 0
    rows = DATA[batch][:size]
    if aggregate_fn is not None:
        return aggregate_fn(rows)
    if batch_fn is not None:
        results = batch_fn(rows, workers=workers, totals=totals)
        if totals:
            return list(results)
        for x, y in results:
            payout += x
            fee += y
    else:
        for a, r in rows:
            x, y = split(a, r)
            payout += x
            fee += y
    return [payout, fee]


if __name__ == "__main__":
    if sys.argv[1] == "profile":
        profile = cProfile.Profile()
        profile.enable()
        for batch in range(16):
            calculate(batch, 4096)
            payments.refund(100, 1)
        profile.disable()
        profile.dump_stats(sys.argv[2])
        Path(sys.argv[3]).write_text(json.dumps(DATA[0][:256]))
    else:
        import uvicorn

        mode, folder = sys.argv[1:3]
        if mode in ("auto", "loop", "active", "restored", "shadow", "rollout"):
            if mode == "auto":
                sys.path.insert(0, folder)
                from aggregate_001 import settle_rows
            else:
                from settlement import settle_rows

                if hasattr(settle_rows, "__wrapped__") != (mode in ("active", "shadow", "rollout")):
                    raise RuntimeError("Unexpected activation state")
            if mode == "rollout":
                state = settle_rows.pyxiom_rollout()
                if state["stage"] != 100 or state["reason"]:
                    raise RuntimeError(state)
            if mode == "shadow":
                @app.get("/shadow")
                async def status():
                    return settle_rows.pyxiom_shadow()
            aggregate_fn = settle_rows
        if mode == "python":
            sys.path.insert(0, folder)
            from optimized import split_payment as split
        if mode in ("rust", "batch", "batch4", "totals", "totals4"):
            sys.path.insert(0, str(Path(folder) / "native"))
            import pyxiom_native

            pyxiom_native.fallback = payments.split_payment
            split = pyxiom_native.split_payment
            if mode != "rust":
                batch_fn = pyxiom_native.split_payment_batch
                workers = 4 if mode.endswith("4") else 1
                totals = mode.startswith("totals")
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
        sock = config.bind_socket()
        print(sock.getsockname()[1], flush=True)
        uvicorn.Server(config).run(sockets=[sock])
