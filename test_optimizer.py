import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from test_pyxiom import CLI, NATIVE_MODULE, ROOT
from src.optimizer import candidates

HEADER = """def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures total: result[0] + result[1] == amount
"""


class OptimizationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "payments.py"

    def invoke(self, cmd, *args, error=False):
        proc = subprocess.run([CLI, cmd, self.file, *args], capture_output=True)
        self.assertEqual(proc.returncode, 2 if error else 0, proc.stdout + proc.stderr)
        return json.loads(proc.stdout)

    def test_reject_change_before_benchmark(self):
        self.file.write_text(
            HEADER
            + "    if amount == 101:\n        return amount-1,1\n    return amount,0\n"
        )
        report = self.invoke("optimize")
        self.assertEqual(report["status"], "NO_OPTIMIZATION")
        self.assertTrue(report["trials"])
        self.assertTrue(all("timing" not in t for t in report["trials"]))

    def test_inline_single_return(self):
        source = (
            "def fee(total: int, percent: int) -> int:\n    return total * percent // 100\n\n"
            + HEADER
            + "    f = fee(amount, rate)\n    return amount-f, f\n"
        )
        item = candidates(source, "split_payment")["items"][0]
        self.assertIn("inline_helper", item["changes"])
        self.assertIn("f = amount * rate // 100", item["source"])
        self.file.write_text(source)
        report = self.invoke("optimize")
        self.assertEqual(report["trials"][0]["proof"], "EQUIVALENT")

    def test_cse_invalidation(self):
        source = (
            HEADER
            + "    x = amount * rate\n    rate = rate + 1\n    f = x + amount * rate\n    return amount-f, f\n"
        )
        self.assertFalse(candidates(source, "split_payment")["items"])
        source = (ROOT / "benches/optimizer/repeated.py").read_text()
        item = candidates(source, "split_payment")["items"][0]
        self.assertIn("payout = amount - fee", item["source"])

    def test_benchmark_review_and_write(self):
        source = (
            HEADER
            + "    dead = amount * rate\n"
            + "    dead = dead * 2 + rate\n" * 16
            + "    return amount,0\n"
        )
        self.file.write_bytes(source.replace("\n", "\r\n").encode())
        before = self.file.read_bytes()
        self.invoke("optimize", "--write", error=True)
        plan = self.invoke("optimize")
        self.assertEqual(plan["proof"], "EQUIVALENT")
        self.assertTrue(plan["timing"]["accepted"])
        self.assertEqual(self.file.read_bytes(), before)
        self.file.write_bytes(before + b"\r\n")
        self.invoke("optimize", "--approve", plan["id"], "--write", error=True)
        self.file.write_bytes(before)
        result = self.invoke("optimize", "--approve", plan["id"], "--write")
        self.assertEqual(result["status"], "APPLIED")
        self.assertNotIn("dead", self.file.read_text())
        self.assertTrue(self.file.read_text().startswith(HEADER))
        self.assertNotIn(b"\n", self.file.read_bytes().replace(b"\r\n", b""))

    def test_bad_inputs_and_unsupported(self):
        self.file.write_text(HEADER + "    return amount,0\n")
        data = self.root / "inputs.json"
        data.write_text("[[0,2]]")
        self.invoke("optimize", "--inputs", data, error=True)
        self.invoke("optimize", "--timeout-ms", "0", error=True)
        self.file.write_text(HEADER + "    return amount,1\n")
        self.invoke("optimize", error=True)
        self.invoke("native", "--out", self.root / "build", error=True)
        self.assertFalse((self.root / "build").exists())

    def test_preserve_body_comment(self):
        self.file.write_text(
            HEADER + "    x = amount + 0  # important\n    return x,0\n"
        )
        self.assertEqual(self.invoke("optimize")["status"], "NO_OPTIMIZATION")

    def test_native_floor_branches_and_overflow(self):
        self.file.write_text(
            HEADER
            + """    if rate == 0:
        return amount, 0
    f = (-amount * rate) // 100
    return amount - f, f
"""
        )
        out = self.root / "extension"
        build = self.invoke("native", "--out", out)
        self.assertEqual(Path(build["module"]), out / NATIVE_MODULE)
        self.assertTrue((out / NATIVE_MODULE).is_file())
        self.invoke("native", "--out", out, error=True)
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-S",
                "-c",
                """
import sys
sys.path.insert(0,sys.argv[1])
import pyxiom_native as p
assert p.split_payment(101,10)==(112,-11)
assert p.split_payment(1,0)==(1,0)
pairs = [(101,10), (1,0), (101,100)]
assert p.split_payment_batch(pairs,workers=2)==[(112,-11),(1,0),(202,-101)]
assert p.split_payment_batch(pairs,totals=True)==(315,-112)
try: p.split_payment(2**100,10)
except ValueError: pass
else: raise AssertionError()
p.fallback=lambda a,r:(a,r)
assert p.split_payment(2**100,10)==(2**100,10)
assert p.split_payment(2**63-1,100)==(2**63-1,100)
assert p.split_payment_batch([(2**63-1,100), (1,0)],workers=2,totals=True)==(2**63,100)
assert p.split_payment(-1,1)==(-1,1)
try: p.split_payment(True,1)
except TypeError: pass
else: raise AssertionError()
""",
                str(out),
            ],
            check=True,
        )
