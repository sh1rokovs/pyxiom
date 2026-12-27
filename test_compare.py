import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_pyxiom import CLI, ROOT, create_test_link

BASE = """def fee(amount: int, rate: int, mode: int) -> int:
    #@ requires rate >= 0
    #@ ensures exact: result == amount * rate // 100
    return amount * rate // 100


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures total: result[0] + result[1] == amount
    #@ ensures safe: result[1] >= 0
    if amount >= 1000:
        f = fee(amount, rate, 1)
        return amount - f, f
    return amount, 0
"""

PLAIN = """def split_payment(amount: int, rate: int) -> tuple[int, int]:
    if amount >= 1000:
        return amount - 1, 1
    return amount, 0
"""


class GitComparison(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "sample file.py"
        self.git("init", "-q")
        self.commit(BASE)

    def git(self, *args):
        return subprocess.check_output(
            [
                "git",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.invalid",
                "-c",
                "commit.gpgsign=false",
                "-c",
                "core.hooksPath=/dev/null",
                *args,
            ],
            cwd=self.root,
        )

    def commit(self, text):
        self.file.write_text(text)
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")

    def cli(self, *args, status):
        proc = subprocess.run([CLI, *args], cwd=self.root, capture_output=True)
        expected = (
            0
            if status in ("NO_CHANGES", "EQUIVALENT")
            else 2
            if status == "ERROR"
            else 1
        )
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        result = json.loads(proc.stdout)
        self.assertEqual(result["status"], status, result)
        return result

    def compare(self, text, status, *args):
        self.file.write_text(text)
        return self.cli("compare", self.file.name, *args, status=status)

    def test_ci_requires_proof_even_when_baseline_is_equivalent(self):
        examples = self.root / "examples"
        examples.mkdir()
        for name in ("correct.py", "branches.py"):
            (examples / name).write_bytes((ROOT / "examples" / name).read_bytes())
        self.commit(BASE)
        command = [sys.executable, ROOT / ".github/scripts/check_contracts.py", "HEAD"]
        subprocess.run(command, cwd=self.root, check=True, capture_output=True)

        # The remaining rules still hold. Neither a weaker base nor a successful
        # compare may allow a required postcondition to disappear.
        payment = examples / "correct.py"
        payment.write_text("".join(
            line for line in payment.read_text().splitlines(keepends=True)
            if "ensures fee:" not in line
        ))
        for expected in ("BLOCKED", "EQUIVALENT"):
            result = subprocess.run(command, cwd=self.root, capture_output=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            reports = self.root / "target/contracts"
            proof = json.loads((reports / "correct-prove.json").read_bytes())
            comparison = json.loads((reports / "correct-compare.json").read_bytes())
            self.assertEqual(proof["status"], "PROVED")
            self.assertEqual(comparison["status"], expected)
            if expected == "BLOCKED":
                self.git("add", "examples/correct.py")
                self.git("commit", "-qm", "base without fee rule")

    def test_boundary_and_semantic_refactor(self):
        report = self.compare(BASE.replace(">= 1000", "> 1000"), "CHANGED")
        self.assertEqual(report["base"], self.git("rev-parse", "HEAD").decode().strip())
        self.assertEqual(
            report["revision"], hashlib.sha256(self.file.read_bytes()).hexdigest()
        )
        change = report["functions"]["split_payment"]
        self.assertEqual(change["input"]["amount"], 1000)
        self.assertEqual(change["current"], [1000, 0])
        self.assertEqual(change["original"][1], change["input"]["rate"] * 10)
        self.assertNotEqual(change["current"], change["original"])
        self.compare(
            BASE.replace(">= 1000", "> 999")
            .replace("amount > 0", "amount >= 1")
            .replace("result[1] >= 0", "not (result[1] < 0)"),
            "EQUIVALENT",
        )

    def test_uncontracted_and_unbounded(self):
        self.commit(PLAIN)
        huge = 10**32
        text = PLAIN.replace(
            "    if amount >=",
            f"    if amount == {huge} and rate == -123:\n        return amount, 0\n    if amount >=",
        )
        delta = self.compare(text, "CHANGED")["functions"]["split_payment"]
        self.assertEqual(delta["input"], {"amount": huge, "rate": -123})
        self.assertEqual(delta["current_proof"], "NO_POSTCONDITIONS")
        self.compare(PLAIN, "EQUIVALENT")

    def test_protect_independent_of_implementation(self):
        report = self.compare(
            BASE.replace("result[1] >= 0", "result[1] >= -1"), "BLOCKED"
        )
        change = report["contracts"]["split_payment"]["changes"][0]
        self.assertEqual(change["kind"], "WEAKENED")
        self.assertEqual(change["result"][1], -1)
        self.assertEqual(report["functions"]["split_payment"]["status"], "EQUIVALENT")
        helper = self.compare(
            BASE.replace("result == amount", "result <= amount"),
            "BLOCKED",
            "--function",
            "split_payment",
        )
        self.assertEqual(helper["contracts"]["fee"]["changes"][0]["kind"], "WEAKENED")
        self.compare(BASE.replace("rate >= 0", "rate >= 0 and mode == 1"), "BLOCKED")

    def test_review_and_removal(self):
        for old, new, status, kind in [
            ("amount > 0", "amount > 1", "BLOCKED", "DOMAIN_NARROWED"),
            ("amount > 0", "amount >= 0", "REVIEW_REQUIRED", "DOMAIN_EXPANDED"),
            (
                "result[1] >= 0",
                "0 <= result[1] <= amount",
                "REVIEW_REQUIRED",
                "STRENGTHENED",
            ),
            ("    #@ ensures safe: result[1] >= 0\n", "", "BLOCKED", "REMOVED"),
            (
                "    if amount",
                "    #@ ensures payout: result[0] >= 0\n    if amount",
                "REVIEW_REQUIRED",
                "ADDED",
            ),
        ]:
            with self.subTest(kind=kind):
                result = self.compare(BASE.replace(old, new), status)
                self.assertEqual(
                    result["contracts"]["split_payment"]["changes"][0]["kind"], kind
                )

    def test_batch_and_deleted(self):
        self.cli("verify", "--diff", "HEAD", "--format", "json", status="NO_CHANGES")
        self.commit(BASE.replace(">= 1000", "> 1000"))
        self.cli("verify", "--diff", "HEAD~1", status="CHANGED")
        new = self.root / "added.py"
        new.write_text(PLAIN)
        self.cli("compare", status="REVIEW_REQUIRED")
        self.file.unlink()
        result = self.cli("compare", status="BLOCKED")
        self.assertEqual(result["files"][self.file.name]["reason"], "FILE_REMOVED")
        self.assertEqual(result["files"]["added.py"]["reason"], "FILE_ADDED")

    def test_change_in_second_entry_and_removed_symbol(self):
        archive = PLAIN.replace("split_payment", "archive")
        self.commit(BASE + "\n" + archive)
        self.compare(BASE + "\n" + archive.replace(">= 1000", "> 1000"), "CHANGED")
        self.compare(
            BASE + "\n" + archive.replace(">= 1000", "> 1000"),
            "EQUIVALENT",
            "--function",
            "split_payment",
        )
        removed = self.compare(BASE, "BLOCKED", "--function", "split_payment")
        self.assertEqual(removed["contracts"]["archive"]["reason"], "FUNCTION_REMOVED")

    def test_changed_and_disproved(self):
        result = self.compare(
            BASE.replace("return amount, 0", "return amount, 1"), "BLOCKED"
        )
        changed = result["functions"]["split_payment"]
        self.assertEqual(changed["status"], "CHANGED")
        self.assertEqual(changed["current_proof"], "DISPROVED")
        self.assertEqual(changed["violations"]["total"]["status"], "DISPROVED")

    def test_disjoint_domains(self):
        self.commit(
            PLAIN.replace("    if amount", "    #@ requires amount < 0\n    if amount")
        )
        result = self.compare(
            self.file.read_text().replace("amount < 0", "amount >= 0"), "BLOCKED"
        )
        self.assertEqual(result["functions"]["split_payment"]["status"], "INCONCLUSIVE")

    def test_fail_closed(self):
        self.compare(BASE, "INCONCLUSIVE", "--timeout-ms", "0")
        self.compare(
            BASE.replace("return amount, 0", "return unknown(amount), 0"),
            "INCONCLUSIVE",
        )
        self.compare(BASE.replace("return amount, 0", "f = 0"), "INCONCLUSIVE")
        self.compare(BASE, "ERROR", "--base", "missing-ref")
        self.cli("compare", "../other.py", status="ERROR")

    def test_refuse_broken_symlink(self):
        self.file.unlink()
        create_test_link(self.file, self.root / "missing.py")
        self.cli("compare", self.file.name, status="ERROR")
