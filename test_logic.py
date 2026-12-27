import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_pyxiom import BRANCHES, CLI, CORRECT, ROOT, prove


class LogicTests(unittest.TestCase):
    def test_mutation_offsets_are_original_utf8_bytes(self):
        source = ("# платёж\r\n" + CORRECT.replace("\n", "\r\n")).encode()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "example.py"
            path.write_bytes(source)
            report = json.loads(subprocess.run([CLI, "mutate", path], capture_output=True).stdout)
            self.assertTrue(report["mutants"])
            for item in report["mutants"]:
                start = item["byte"]
                token = item["from"].encode()
                self.assertEqual(source[start:start + len(token)], token)

    def test_short_circuit(self):
        for test in (
            "rate == 0 or commission(amount, rate) < 0",
            "not (rate != 0 and commission(amount, rate) >= 0)",
        ):
            source = BRANCHES.replace("if rate == 0:", f"if {test}:")
            self.assertEqual(prove(source)["status"], "PROVED")
            wrong = prove(
                source.replace("rate == 0 or", "rate == 0 and").replace(
                    "rate != 0 and", "rate != 0 or"
                )
            )
            self.assertEqual(wrong["status"], "DISPROVED")
            self.assertTrue(
                any(p.get("kind") == "requires" for p in wrong["properties"].values())
            )

    def test_boolean_contract(self):
        source = CORRECT.replace(
            "amount > 0", "not amount <= 0 and (rate == 10 or rate == 20)"
        )
        source = source.replace(
            "result[0] >= 0", "rate != 10 and rate != 20 or not result[0] < 0"
        )
        self.assertEqual(prove(source)["status"], "PROVED")
        wrong = prove(source.replace("not result[0] < 0", "not result[0] >= 0"))
        self.assertEqual(wrong["status"], "DISPROVED")
        self.assertIn(
            wrong["properties"]["seller_nonnegative"]["input"]["rate"], (10, 20)
        )

    def test_integer_operands(self):
        s = CORRECT.replace("amount * rate", "amount * (rate and (rate or 1))")
        self.assertEqual(prove(s)["status"], "PROVED")

    def test_precedence_and_join(self):
        s = CORRECT.replace(
            "    platform =",
            """    if not rate or rate > 0 and amount < 0:
        rate = 0
    platform =""",
        )
        self.assertEqual(prove(s)["status"], "PROVED")

    def test_mutants(self):
        def audit(path, *args):
            p = subprocess.run(
                [CLI, "mutate", ROOT / path, *args], capture_output=True, check=False
            )
            return json.loads(p.stdout)

        good = audit("examples/correct.py")
        signed = audit("reports/repair_v2/13-mcp.py")
        self.assertEqual(signed["unresolved"], 0)
        self.assertTrue(
            any(
                m["from"] == "-" and m["to"] == "+" and m["status"] == "KILLED"
                for m in signed["mutants"]
            )
        )
        self.assertEqual(good["score"], 1)
        self.assertEqual(good["status"], "DETECTED")
        weak = audit("reports/repair/04-control.py")
        self.assertEqual(weak["status"], "GAPS")
        self.assertGreater(weak["equivalent"], 0)
        self.assertTrue(
            any(
                m["from"] == "and" and m["status"] == "SURVIVED"
                for m in weak["mutants"]
            )
        )
        for m in weak["mutants"]:
            if m["status"] == "SURVIVED":
                self.assertNotEqual(m["original"], m["mutant"])
        self.assertEqual(audit("examples/rounding.py")["status"], "BASELINE_FAILED")
        self.assertEqual(
            audit("examples/correct.py", "--timeout-ms", "0")["baseline"]["status"],
            "TIMEOUT",
        )

    def test_value_with_conditional_call(self):
        source = BRANCHES.replace(
            "    if rate == 0:\n        return amount, 0\n    platform = commission",
            "    platform = rate and commission",
        )
        self.assertIn("rate and commission", source)
        self.assertEqual(prove(source)["status"], "PROVED")
        bad = prove(source.replace("rate and commission", "rate or commission"))
        self.assertEqual(bad["status"], "DISPROVED")

    def test_surviving_witnesses_in_python(self):
        path = ROOT / "benches/repair_v2/cases/05.py"
        source = path.read_bytes()
        report = json.loads(
            subprocess.run(
                [CLI, "mutate", path], capture_output=True, check=False
            ).stdout
        )
        self.assertEqual(report["status"], "GAPS")
        for item in report["mutants"]:
            if item["status"] != "SURVIVED":
                continue
            i = item["byte"]
            j = i + len(item["from"].encode())
            self.assertEqual(source[i:j], item["from"].encode())
            changed = source[:i] + item["to"].encode() + source[j:]
            for code, key in [(source, "original"), (changed, "mutant")]:
                env = {}
                exec(code, env)  # noqa: S102 - reviewed local fixtures
                a, r = item["input"]["amount"], item["input"]["rate"]
                self.assertEqual(list(env["split_payment"](a, r)), item[key])

    def test_clarify_cli(self):
        for path, code, status in [
            ("examples/correct.py", 0, "DETECTED"),
            ("reports/repair/04-control.py", 1, "GAPS"),
        ]:
            proc = subprocess.run(
                [CLI, "clarify", ROOT / path], capture_output=True, check=False
            )
            self.assertEqual(proc.returncode, code)
            report = json.loads(proc.stdout)
            self.assertEqual(report["status"], status)
            self.assertEqual(bool(report["questions"]), bool(code))
            self.assertNotIn("mutants", report)
            self.assertEqual(
                len(report["questions"]), min(5, report["distinct_inputs"])
            )
            for question in report["questions"]:
                self.assertIn("?", question["question"])
