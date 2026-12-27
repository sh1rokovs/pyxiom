import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from src.optimizer import select
from test_pyxiom import CLI, NATIVE_MODULE, ROOT


class AccelerationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "payments.py"
        self.file.write_bytes(
            (ROOT / "benches/accelerate/service/payments.py").read_bytes()
        )

    def run_cli(self, *args, code=0):
        proc = subprocess.run([CLI, "accelerate", *args], capture_output=True)
        self.assertEqual(proc.returncode, code, proc.stderr + proc.stdout)
        return json.loads(proc.stdout)

    def test_choice_requires_consistency_and_margin(self):
        base = {"original": [100] * 12}
        self.assertEqual(select(base | {"rust": [10] * 9 + [100] * 3})[1], "original")
        py = base | {"python_0": [90] * 12}
        self.assertEqual(select(py | {"rust": [89] * 12})[1], "python_0")
        self.assertEqual(select(py | {"rust": [50] * 12})[1], "rust")
        self.assertEqual(select(base | {"rust": [98] * 12})[1], "original")

    def test_sample_ranking_and_validation(self):
        original = self.file.read_bytes()
        (self.root / "unsupported.py").write_text("import os\nraise RuntimeError()")
        report = self.run_cli(self.root, "--top", "1")
        self.assertEqual(report["ranking"], "sample_ns_per_call")
        self.assertEqual(report["ranked"], 2)
        self.assertEqual(len(report["results"]), 1)
        self.assertEqual(len(report["skipped"]), 1)
        self.assertEqual(self.file.read_bytes(), original)
        self.assertNotIn("directory", report["results"][0])
        bad = self.root / "bad.json"
        bad.write_text("[[0,10]]")
        result = self.run_cli(self.file, "--inputs", bad, code=1)
        self.assertEqual(result["status"], "NO_TARGETS")
        self.assertIn("Outside requires", result["skipped"][0]["reason"])

    def test_profile_matches_path_line_name(self):
        workload = self.root / "workload.py"
        workload.write_text(
            "from payments import refund\nfor i in range(100): refund(10,1)\n"
        )
        stats = self.root / "profile"
        subprocess.run(
            [sys.executable, "-m", "cProfile", "-o", stats, workload], check=True
        )
        out = self.root / "out"
        original = self.file.read_bytes()
        result = self.run_cli(self.file, "--profile", stats, "--out", out)
        self.assertEqual(json.loads((out / "report.json").read_text()), result)
        row = result["results"][0]
        self.assertEqual(row["function"], "refund")
        self.assertEqual(row["profile_calls"], 100)
        self.assertEqual(result["ranked"], 1)
        self.assertIn("rust", row["median_ns"])
        self.assertTrue((Path(row["directory"]) / "native" / NATIVE_MODULE).is_file())
        self.assertEqual(original, self.file.read_bytes())
        self.run_cli(self.file, "--profile", stats, "--out", out, code=2)
        captured = self.run_cli(self.file, "--workload", workload)
        self.assertEqual(captured["results"][0]["profile_calls"], 100)
        self.file.write_bytes(b"\n" + original)
        self.run_cli(self.file, "--profile", stats, code=1)

    def test_contract_required_for_native(self):
        self.file.write_text(
            "def split_payment(amount: int, rate: int) -> tuple[int, int]:\n    return amount, 0\n"
        )
        result = self.run_cli(self.file)["results"][0]
        self.assertNotIn("rust", result["median_ns"])
        self.assertEqual(result["choice"], "original")

    def test_example_directives(self):
        p = ROOT / "benches/optimizer/repeated.py"
        status = json.loads(subprocess.check_output([CLI, "prove", p]))
        self.assertIn("fee", status["properties"])
        self.assertEqual(status["status"], "PROVED")
