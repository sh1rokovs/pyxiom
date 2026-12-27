import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.rollout import _px_rollout


def make_candidate(fn):
    # Use a separate namespace just as the generated extension wrapper does.
    import types

    return types.FunctionType(fn.__code__, fn.__globals__.copy())


def reference(rows):
    return [sum(rows), 0]


class RolloutTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "state.db"
        _px_rollout(self.db, action="init")

    def bind(self, fn):
        run = _px_rollout(self.db, reference, make_candidate(fn))
        self.addCleanup(run.pyxiom_close)
        return run

    def test_loss_window_and_shared_stop(self):
        one = self.bind(reference)
        other = self.bind(reference)
        times = []
        for i in range(20):
            base = i * 50000
            times.extend(
                [base, base + 1000, base + 2000, base + (20000 if i < 16 else 3000)]
            )
        with patch("time.perf_counter_ns", side_effect=times):
            for _ in range(19):
                self.assertEqual(one([1]), [1, 0])
            self.assertIsNone(one.pyxiom_rollout()["reason"])
            self.assertEqual(one([1]), [1, 0])
        self.assertEqual(other.pyxiom_rollout()["reason"], "performance")
        self.assertEqual(other([2]), [2, 0])
        self.assertEqual(other.pyxiom_rollout()["stages"][0]["calls"], 20)

    def test_error_and_fallback(self):
        def broken(rows):
            raise ValueError("secret")

        run = self.bind(broken)
        with self.assertLogs("pyxiom.rollout") as logs:
            self.assertEqual(run([7]), [7, 0])
        self.assertNotIn("secret", str(logs.output))
        self.assertEqual(run.pyxiom_rollout()["reason"], "native_error")

    def test_unsampled_rust_and_checked_mismatch(self):
        import sqlite3

        from contextlib import closing

        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE control SET stage=100")
        run = self.bind(lambda rows: [999, 0])
        with patch("random.Random.randrange", side_effect=[0, 99, 0, 0]):
            self.assertEqual(run([7]), [999, 0])
            with self.assertLogs("pyxiom.rollout"):
                self.assertEqual(run([7]), [7, 0])
            self.assertEqual(run([9]), [9, 0])
        self.assertEqual(run.pyxiom_rollout()["reason"], "mismatch")

    def test_manual_stop_and_missing_state(self):
        run = self.bind(lambda rows: [999, 0])
        _px_rollout(self.db, action="stop")
        self.assertEqual(run([7]), [7, 0])
        self.assertEqual(run.pyxiom_rollout()["reason"], "manual")
        run.pyxiom_close()
        self.db.rename(self.db.with_suffix(".old"))
        fresh = self.bind(lambda rows: [999, 0])
        self.assertEqual(fresh([7]), [7, 0])
        self.assertEqual(fresh.pyxiom_rollout()["reason"], "storage_error")
