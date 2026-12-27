import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_pyxiom import CLI, prove
from test_answers import answer

SOURCE = """def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and -100 <= rate <= 100
    #@ ensures sum: result[0] + result[1] == amount
    return amount, 0
"""


class RuleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "payments.py"
        self.path.write_text(SOURCE)

    def record(self, points, error=False):
        batch = self.path.with_suffix(".json")
        batch.write_text(json.dumps([answer(*p) for p in points]))
        proc = subprocess.run(
            [CLI, "record", self.path, "--answers", batch, "--write"],
            capture_output=True,
        )
        self.assertEqual(proc.returncode, 2 if error else 0, proc.stdout)

    def query(self, *args, error=False):
        proc = subprocess.run(
            [CLI, "generalize", self.path, *args], capture_output=True
        )
        self.assertEqual(proc.returncode, 2 if error else 0, proc.stdout + proc.stderr)
        return json.loads(proc.stdout)

    def test_review_gate_and_regression(self):
        self.path.write_bytes(
            SOURCE.replace("return amount, 0", "return amount - 3, 3")
            .replace("\n", "\r\n")
            .encode()
        )
        self.record([(17, 6, 3), (17, 8, 3)])
        original = self.path.read_bytes()
        tests = self.path.with_name("test_pyxiom_payments_split_payment.py")
        unchanged = tests.read_bytes()
        plan = self.query()
        self.assertEqual(plan["status"], "REVIEW_REQUIRED")
        self.assertEqual(plan["revision"], hashlib.sha256(original).hexdigest())
        rule = next(r for r in plan["proposals"] if r["fee"] == "3")
        self.assertEqual(rule["example"], [17, 7, 3])
        self.assertEqual(rule["new_inputs"], 1)
        self.assertEqual(rule["support"], [[17, 6, 3], [17, 8, 3]])
        args = ["--approve", rule["id"], "--revision", plan["revision"]]
        for flags in [
            [],
            args[:2],
            ["--approve", "unknown", *args[2:]],
            args[:-1] + ["wrong"],
        ]:
            self.query(*flags, "--write", error=True)
        preview = self.query(*args)
        self.assertEqual(self.path.read_bytes(), original)
        self.query(*args, "--write")
        self.assertEqual(self.path.read_bytes(), preview["source"].encode())
        self.assertNotIn(b"\n", self.path.read_bytes().replace(b"\r\n", b""))
        self.assertEqual(tests.read_bytes(), unchanged)
        self.query(*args, "--write", error=True)
        self.assertEqual(self.query()["status"], "NO_RULES")
        self.record([(17, 7, 4)], error=True)
        good = self.path.read_text()
        bad = good.replace(
            "    return",
            "    if rate == 7 and amount == 17:\n        return amount, 0\n    return",
        )
        self.assertEqual(prove(good)["status"], "PROVED")
        self.assertEqual(prove(bad)["status"], "DISPROVED")
        self.assertEqual(
            prove(bad.replace("amount == 17:", "amount == 18:"))["status"], "PROVED"
        )

    def test_limits_and_conflicting_support(self):
        self.assertEqual(self.query()["status"], "NO_RULES")
        self.record([(1, 1, 0)])
        self.assertFalse(self.query()["proposals"])
        self.record([(2, 1, 0), (3, 1, 99), (5, 1, 0)])
        self.assertFalse(self.query()["proposals"])

    def test_ambiguous_rounding_requires_review(self):
        self.record([(50, 2, 1), (50, 4, 2)])
        plan = self.query()
        disagreement = plan["disagreements"][0]
        self.assertEqual((disagreement["amount"], disagreement["rate"]), (50, 3))
        self.assertEqual({o["fee"] for o in disagreement["options"]}, {1, 2})
        self.assertNotIn("pyxiom_rule_", self.path.read_text())
        self.record([(50, 3, 2)])
        self.assertEqual(self.query()["status"], "NO_RULES")

    def test_oversized_rectangle(self):
        self.record([(1, 1, 0), (10**18, 1, 0)])
        self.assertTrue(self.query()["limited"])
        self.assertFalse(self.query()["proposals"])

    def test_holes_in_domain_or_postcondition(self):
        for constraint in [
            "requires amount != 4",
            "ensures hole: amount != 4 or result[1] == 42",
        ]:
            self.path.write_text(
                SOURCE.replace("    return", f"    #@ {constraint}\n    return")
            )
            self.record([(3, 1, 1), (5, 1, 1)])
            self.assertEqual(self.query()["status"], "NO_RULES")

    def test_negative_rounding_and_tampered_answer(self):
        self.record([(100, -1, -1), (102, -1, -2)])
        plan = self.query()
        self.assertIn("amount * rate // 100", [r["fee"] for r in plan["proposals"]])
        self.path.write_text(
            self.path.read_text().replace("pyxiom_answer_100", "pyxiom_answer_99")
        )
        self.query(error=True)
