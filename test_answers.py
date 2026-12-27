import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_pyxiom import create_test_link, CLI, ROOT


def answer(a, r, fee):
    return {"input": {"amount": a, "rate": r}, "answer": [a - fee, fee]}


class AnswerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "payments.py"
        self.source.write_bytes((ROOT / "reports/repair_v3/03-control.py").read_bytes())
        self.output = self.root / "test_pyxiom_payments_split_payment.py"
        self.batch = self.root / "answers.json"
        self.point = answer(5030, 5, 250)

    def record(self, answers, *args, write=True, error=False):
        self.batch.write_text(json.dumps(answers))
        cmd = [CLI, "record", self.source, "--answers", self.batch, *args]
        if write:
            cmd.append("--write")
        proc = subprocess.run(cmd, capture_output=True, check=False)
        self.assertEqual(proc.returncode, 2 if error else 0, proc.stdout + proc.stderr)
        return json.loads(proc.stdout)

    def test_preview_write_failure_then_fix(self):
        raw = self.source.read_bytes()
        plan = self.record([self.point], write=False)
        self.assertEqual(plan["revision"], hashlib.sha256(raw).hexdigest())
        self.assertFalse(self.output.exists())
        self.assertEqual(raw, self.source.read_bytes())
        self.record([self.point], "--revision", "bad", error=True)
        result = self.record([self.point, self.point], "--revision", plan["revision"])
        self.assertEqual(result["added"], 1)
        self.assertEqual(plan["source"].encode(), self.source.read_bytes())
        self.assertEqual(plan["tests"].encode(), self.output.read_bytes())
        self.assertEqual(self.record([self.point])["added"], 0)
        self.assertEqual(self.record([answer(5050, 1, 48)])["total"], 2)
        for ok in [False, True]:
            proof = subprocess.run(
                [CLI, "prove", self.source], capture_output=True, check=False
            )
            self.assertEqual(
                json.loads(proof.stdout)["status"], "PROVED" if ok else "DISPROVED"
            )
            tests = subprocess.run(
                [sys.executable, "-B", "-m", "unittest", "-q"],
                cwd=self.root,
                capture_output=True,
                check=False,
            )
            self.assertEqual(tests.returncode, 0 if ok else 1, tests.stderr)
            self.assertIn(b"Ran 2 tests", tests.stderr)
            if not ok:
                self.source.write_text(
                    self.source.read_text().replace(
                        "version == 2 and amount < 5000", "version == 2"
                    )
                )

    def test_invalid_answers_do_not_change_files(self):
        raw = self.source.read_bytes()
        for batch in [
            [],
            [answer(0, 5, 1)],
            [self.point, answer(5030, 5, 249)],
            [answer(1, 10, -5)],
            [answer(1, 5, 1.5)],
            [answer(True, 5, 0)],
            [{"input": {"amount": 1, "rate": 5}, "answer": [1, 1]}],
        ]:
            self.record(batch, error=True)
            self.assertEqual(raw, self.source.read_bytes())
            self.assertFalse(self.output.exists())
        self.record([self.point])
        self.record([answer(5030, 5, 249)], error=True)
        self.output.write_text("# handwritten\n")
        self.record([answer(5050, 1, 48)], error=True)
        self.assertEqual(self.output.read_text(), "# handwritten\n")

    def test_crlf_large_negative_and_revision(self):
        raw = (
            ("# пример\n" + (ROOT / "reports/repair_v3/04-control.py").read_text())
            .replace("\n", "\r\n")
            .encode()
        )
        self.source.write_bytes(raw)
        item = answer(10**40, -1, -83)
        result = self.record([item])
        updated = self.source.read_bytes()
        self.assertNotIn(b"\n", updated.replace(b"\r\n", b""))
        self.assertEqual(result["revision"], hashlib.sha256(updated).hexdigest())
        self.assertEqual(self.record([item])["added"], 0)
        self.assertIn(str(10**40), self.output.read_text())

    def test_symlink(self):
        create_test_link(self.output, self.batch)
        self.record([self.point], error=True)
        self.assertTrue(self.output.is_symlink())

    def test_reserved_key(self):
        self.source.write_text(
            self.source.read_text().replace(
                "ensures bounds:", "ensures pyxiom_answer_4_2:"
            )
        )
        self.assertIn("reserved", self.record([self.point], error=True)["reason"])
