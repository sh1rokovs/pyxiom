import importlib.util
import json
import subprocess
import tempfile
import unittest
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

from test_pyxiom import CLI, ROOT

SERVICE = ROOT / "benches/accelerate/service"
LOOP = (SERVICE / "settlement.py").read_text()


def load_wrapper(path):
    spec = importlib.util.spec_from_file_location("bundle", path)
    wrapper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(wrapper)
    return wrapper


class AggregationTests(unittest.TestCase):
    def build(self, text, scalar=None):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        src = base / "src"
        src.mkdir()
        kernel = scalar or (SERVICE / "payments.py").read_text().split("def refund")[0]
        (src / "payments.py").write_text(kernel)
        caller = src / "consumer.py"
        caller.write_text(text)
        output = subprocess.check_output(
            [CLI, "accelerate", src, "--out", base / "out"]
        )
        self.assertEqual(caller.read_text(), text)
        return json.loads(output)["results"][0]["aggregations"]

    def check_wrapper(self, item, check):
        # Windows locks imported .pyd files until the interpreter exits.
        self.assertEqual(item["reduction"], "EQUIVALENT")
        with ProcessPoolExecutor(max_workers=1) as pool:
            pool.submit(check, item["output"]).result(timeout=30)

    def test_batch_and_guarded_replay(self):
        self.check_wrapper(self.build(LOOP)["accepted"][0], self.check_replay)

    @staticmethod
    def check_replay(path):
        self = unittest.TestCase()
        wrapper = load_wrapper(path)
        with patch.object(wrapper, "_px_original", side_effect=AssertionError):
            self.assertEqual(wrapper.settle_rows([]), [0, 0])
            self.assertEqual(wrapper.settle_rows(rows=((101, 10), [100, 1])), [190, 11])
        for rows in ([(True, 0)], [(1, 101)], [(2**80, 1)], [(2**62, 0)] * 2):
            expected = wrapper._px_original(rows)
            with patch.object(
                wrapper, "_px_original", wraps=wrapper._px_original
            ) as replay:
                self.assertEqual(wrapper.settle_rows(rows), expected)
                replay.assert_called_once_with(rows)
        events = []

        def stream():
            events.append(1)
            yield 1, 2, 3
            events.append(2)

        with self.assertRaises(ValueError):
            wrapper.settle_rows(stream())
        self.assertEqual(events, [1])

    def test_tuple_and_update_order(self):
        alt = (
            LOOP.replace("payout = fee = 0", "payout, fee = 0, 0")
            .replace("payout += x\n        fee += y", "fee += y\n        payout += x")
            .replace("[payout, fee]", "payout, fee")
        )
        self.check_wrapper(self.build(alt)["accepted"][0], self.check_tuple)

    @staticmethod
    def check_tuple(path):
        unittest.TestCase().assertEqual(load_wrapper(path).settle_rows([(100, 25)]), (75, 25))

    def test_reject_non_equivalent_despite_identical_samples(self):
        kernel = """def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    if amount == 777:
        return 0, amount
    return amount, 0
"""
        # The default sample corpus and extra packs never hit 777.
        result = self.build(LOOP.replace("fee += y", "payout += y"), kernel)
        self.assertFalse(result["accepted"])
        self.assertIn("not equivalent", result["rejected"][0]["reason"])

    def test_reject_effects_aliases_and_control_flow(self):
        variants = [
            ("payout += x", "payout -= x"),
            ("split(amount, rate)", "split(rate, amount)"),
            ("payout += x", "print(x)\n        payout += x"),
            ("fee += y", "if rate: fee += y"),
            ("x, y =", "x, x ="),
            ("fee = 0", "fee = 1"),
            ("fee += y", "fee += x"),
        ]
        prefix, body = LOOP.split("def settle_rows")
        text = prefix + "".join(
            ("def settle_rows" + body)
            .replace(a, b)
            .replace("settle_rows", f"reduce_{i}")
            for i, (a, b) in enumerate(variants)
        )
        result = self.build(text)
        self.assertFalse(result["accepted"])
        self.assertEqual(len(result["rejected"]), len(variants))

    def test_reject_module_rebinding(self):
        for other in (
            "def change():\n    global split\n    split = None",
            "def change(x=(split := None)):\n    pass",
            "@print\ndef change():\n    pass",
        ):
            with self.subTest(other=other):
                result = self.build(LOOP + "\n" + other)
                self.assertFalse(result["accepted"])
                self.assertIn("ambiguous", result["rejected"][0]["reason"])

    def test_module_is_never_executed(self):
        result = self.build(LOOP + "\nraise RuntimeError('unsafe')\n")
        self.assertFalse(result["accepted"])
        self.assertIn("ambiguous", result["rejected"][0]["reason"])
