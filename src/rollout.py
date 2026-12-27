def _px_rollout(database, original=None, candidate=None, action=None, minimum=1):
    """Shared by the isolated CLI and the deployed caller. One DB per build."""
    import builtins as b
    import functools
    import logging
    import os
    import random
    import sqlite3
    import threading
    import time
    from pathlib import Path

    path = Path(database)
    stages = (0, 1, 10, 50, 100)
    audit = {0: 100, 1: 100, 10: 20, 50: 10, 100: 5}
    local = threading.local()

    def connection():
        if path.is_symlink() or not path.is_file():
            raise b.ValueError("Missing rollout database")
        if b.getattr(local, "pid", None) != os.getpid():
            db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=2)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA synchronous=NORMAL")
            local.draw = random.Random().randrange
            local.db = db
            local.pid = os.getpid()
        return local.db

    def close():
        """Release this thread's connection. The next request can reopen it."""
        if b.hasattr(local, "db"):
            local.db.close()
            del local.db, local.pid

    def initialize():
        with path.open("xb"):
            pass
        with connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE control (stage INTEGER PRIMARY KEY, reason TEXT)")
            db.execute("INSERT INTO control VALUES (0, NULL)")
            db.execute("""CREATE TABLE counts (
                stage INTEGER PRIMARY KEY, calls INTEGER DEFAULT 0,
                served INTEGER DEFAULT 0, matched INTEGER DEFAULT 0,
                skipped INTEGER DEFAULT 0, slow INTEGER DEFAULT 0)""")
            db.executemany(
                "INSERT INTO counts(stage) VALUES (?)", [(s,) for s in stages]
            )

    def snapshot():
        db = connection()
        rows = db.execute(
            "SELECT c.stage AS current,c.reason,n.* FROM control c CROSS JOIN counts n ORDER BY n.stage"
        ).fetchall()
        return {
            "stage": rows[0]["current"],
            "reason": rows[0]["reason"],
            "stages": [
                {
                    k: r[k]
                    for k in ("stage", "calls", "served", "matched", "skipped", "slow")
                }
                for r in rows
            ],
        }

    def disable(reason):
        with connection() as db:
            first = db.execute(
                "UPDATE control SET reason=? WHERE reason IS NULL", (reason,)
            ).rowcount
        if first and action is None:
            logging.getLogger("pyxiom.rollout").error(
                "Pyxiom disabled %s.%s (%s)",
                original.__module__,
                original.__name__,
                reason,
            )

    if action is not None:
        try:
            if action == "init":
                initialize()
            elif action == "stop":
                disable("manual")
            return snapshot()
        finally:
            close()
    if candidate is original:
        return original

    skipped = b.object()
    candidate.__globals__["_px_original"] = lambda rows: skipped
    unavailable = threading.Event()

    def fail(reason):
        unavailable.set()
        try:
            disable(reason)
        except b.Exception:
            pass

    def status():
        try:
            return snapshot()
        except b.Exception:
            return {"stage": None, "reason": "storage_error"}

    def record(
        stage, served=False, matched=False, declined=False, started=0, baseline=0
    ):
        # Never hold a database lock while running application code. A late
        # success from another worker cannot promote a newer or stopped stage.
        try:
            with connection() as db:
                db.execute("BEGIN IMMEDIATE")
                current, reason = db.execute("SELECT * FROM control").fetchone()
                if reason is not None:
                    return False
                # Include routing and database lock wait, excluding the
                # reference execution and the final counter write/commit.
                slow = (
                    matched
                    and time.perf_counter_ns() - started - baseline
                    > baseline * 1.2 + 5000
                )
                db.execute(
                    """UPDATE counts SET calls=calls+1, served=served+?,
                    matched=matched+?, skipped=skipped+?, slow=slow+? WHERE stage=?""",
                    (served, matched, declined, slow, stage),
                )
                if matched and current == stage:
                    count, losses = db.execute(
                        "SELECT matched,slow FROM counts WHERE stage=?", (stage,)
                    ).fetchone()
                    if count % 20 == 0:
                        if losses >= 16:
                            db.execute("UPDATE control SET reason='performance'")
                            db.execute(
                                "UPDATE counts SET served=served-? WHERE stage=?",
                                (served, stage),
                            )
                            return False
                        db.execute("UPDATE counts SET slow=0 WHERE stage=?", (stage,))
                        if stage != 100 and count >= (1000 if stage == 0 else 20):
                            db.execute(
                                "UPDATE control SET stage=?",
                                (stages[stages.index(stage) + 1],),
                            )
            return True
        except b.Exception:
            fail("storage_error")
            return False

    @functools.wraps(original)
    def checked(*args, **kwargs):
        if unavailable.is_set():
            return original(*args, **kwargs)
        if not (
            (b.len(args) == 1 and not kwargs)
            or (
                not args
                and b.len(kwargs) == 1
                and original.__code__.co_varnames[0] in kwargs
            )
        ):
            return original(*args, **kwargs)
        rows = args[0] if args else kwargs[original.__code__.co_varnames[0]]
        if b.type(rows) not in (b.list, b.tuple) or b.len(rows) < minimum:
            return original(*args, **kwargs)
        started = time.perf_counter_ns()
        try:
            stage, reason = connection().execute("SELECT * FROM control").fetchone()
            if stage not in stages:
                raise b.ValueError("Invalid stage")
        except b.Exception:
            fail("storage_error")
            return original(*args, **kwargs)
        if reason is not None:
            unavailable.set()
            return original(*args, **kwargs)
        if stage and local.draw(100) >= stage:
            result = original(*args, **kwargs)
            record(stage)
            return result

        compare = local.draw(100) < audit[stage]
        try:
            actual = candidate(*args, **kwargs)
        except b.Exception:
            fail("native_error")
            return original(*args, **kwargs)
        if actual is skipped:
            record(stage, declined=True)
            return original(*args, **kwargs)
        if (
            b.type(actual) not in (b.list, b.tuple)
            or b.len(actual) != 2
            or b.type(actual[0]) is not b.int
            or b.type(actual[1]) is not b.int
        ):
            fail("mismatch")
            return original(*args, **kwargs)
        if not compare:
            if record(stage, served=True):
                return actual
            return original(*args, **kwargs)

        start = time.perf_counter_ns()
        try:
            expected = original(*args, **kwargs)
        except b.Exception:
            fail("python_error")
            raise
        baseline = time.perf_counter_ns() - start
        if b.type(actual) is not b.type(expected) or actual != expected:
            fail("mismatch")
            return expected
        ok = record(
            stage, served=stage != 0, matched=True, started=started, baseline=baseline
        )
        return actual if ok and stage else expected

    checked.pyxiom_close = close
    checked.pyxiom_rollout = status
    return checked
