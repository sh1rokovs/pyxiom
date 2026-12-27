import json
import subprocess
import sys
import unittest
import tempfile
from pathlib import Path

ROOT = Path(__file__).parent
CLI = ROOT / "target/debug/pyxiom"
NATIVE_MODULE = "pyxiom_native.pyd" if sys.platform == "win32" else "pyxiom_native.so"
CORRECT = (ROOT / "examples/correct.py").read_text()


def create_test_link(link, target):
    try:
        link.symlink_to(target)
    except OSError as error:
        if getattr(error, "winerror", None) == 1314:
            raise unittest.SkipTest("Windows requires permission to create symlinks") from error
        raise


def prove(source, timeout_ms=5000):
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "payment.py"
        path.write_text(source)
        proc = subprocess.run([CLI, "prove", path, "--timeout-ms", str(timeout_ms)],
                              capture_output=True)
        return json.loads(proc.stdout)


def replay(case, amount, rate):
    # Execute only trusted test fixtures, outside the verifier.
    code = """
import json, runpy, sys
split = runpy.run_path(sys.argv[1])['split_payment']
print(json.dumps(split(int(sys.argv[2]), int(sys.argv[3]))))
"""
    return json.loads(subprocess.check_output([
        sys.executable, "-I", "-c", code, ROOT / f"examples/{case}.py", str(amount), str(rate)
    ]))


class PilotTests(unittest.TestCase):
    def test_function_wide_effects_after_return(self):
        helper = "def fee(x: int) -> int:\n    return x\n\n"
        entry = """def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ ensures first: result[0] == amount
    return fee(amount), rate
"""
        for dead in ("x = yield 1", "x = yield from ()", "return (fee := amount), rate",
                     "if rate:\n        return (fee := 1), rate"):
            with self.subTest(dead=dead):
                self.assertEqual(prove(helper + entry + "    " + dead + "\n")["status"],
                                 "UNSUPPORTED")
        self.assertEqual(prove(helper + "    x = yield 1\n" + entry)["status"], "UNSUPPORTED")

    def test_known_payment(self):
        self.assertEqual(replay("rounding", 101, 10), [90, 10])
        self.assertEqual(replay("correct", 101, 10), [91, 10])

    def test_cli_and_witnesses(self):
        for case, status, failure in [
            ("correct", "PROVED", None),
            ("rounding", "DISPROVED", "conservation"),
            ("wrong_rate", "DISPROVED", "fee"),
            ("call", "UNSUPPORTED", None),
            ("invalid", "INVALID_CONTRACT", None),
            ("missing", "ERROR", None),
        ]:
            with self.subTest(case=case):
                proc = subprocess.run([CLI, "prove",
                                       f"examples/{case}.py"], cwd=ROOT, capture_output=True)
                self.assertEqual(proc.returncode, {"PROVED": 0, "ERROR": 2}.get(status, 1), proc.stderr)
                report = json.loads(proc.stdout)
                self.assertEqual(report["status"], status)
                if status not in ("PROVED", "DISPROVED"):
                    continue
                properties = report["properties"]
                self.assertEqual(set(properties), {"conservation", "fee", "seller_nonnegative",
                                                   "platform_nonnegative"})
                for key, item in properties.items():
                    if key != failure:
                        self.assertEqual(item["status"], "PROVED")
                        continue
                    self.assertEqual(item["status"], "DISPROVED")
                    amount, rate = item["input"]["amount"], item["input"]["rate"]
                    self.assertTrue(amount > 0 and 0 <= rate <= 100)
                    actual = replay(case, amount, rate)
                    self.assertEqual(actual, item["result"])
                    if key == "conservation":
                        self.assertEqual(sum(actual), amount - 1)
                        self.assertEqual(item["expected_total"], amount)
                        self.assertEqual(item["actual_total"], sum(actual))
                    else:
                        self.assertNotEqual(actual[1], amount * rate // 100)

    def test_contracts_match_document(self):
        spec = (ROOT / "docs/03-technical.md").read_text(encoding="utf-8")
        self.assertIn(CORRECT, spec)
        for case in ("rounding", "wrong_rate", "call"):
            source = (ROOT / f"examples/{case}.py").read_text()
            self.assertEqual(source.splitlines()[:7], CORRECT.splitlines()[:7])

    def test_timeout(self):
        self.assertEqual(prove(CORRECT, timeout_ms=0)["status"], "TIMEOUT")

    def test_rejections(self):
        for code in ["amount // 0", "amount // rate", "True", "amount if rate else 0"]:
            self.assertEqual(prove(CORRECT.replace("amount - platform", code))["status"],
                             "UNSUPPORTED")
        for code in ["#@ typo", "#@ ensures fee: amount > 0"]:
            self.assertEqual(prove(CORRECT.replace("#@ requires amount > 0", code))["status"],
                             "INVALID_CONTRACT")

    def test_original_arguments_and_floor(self):
        source = CORRECT.split("    #@ ensures")[0] + """    #@ ensures floor: result[0] == -1
    #@ ensures original: result[1] == amount
    amount = amount + 1
    return -1 // 2, amount - 1
"""
        self.assertEqual(prove(source)["status"], "PROVED")

    def test_large_negative_input(self):
        n = -(10**65 + 1)
        source = CORRECT.split("    #@ requires")[0] + f"""    #@ requires amount == {n}
    #@ requires rate == 100
    #@ ensures wrong: result[0] >= 0
    return amount // 3, rate
"""
        report = prove(source)
        self.assertEqual(report["status"], "DISPROVED", report)
        item = report["properties"]["wrong"]
        self.assertEqual(item["input"]["amount"], n)
        self.assertEqual(item["result"], [n // 3, 100])

    def test_missing_and_misplaced_contract(self):
        for code in [CORRECT + "    #@ ensures late: rate > 0\n",
                     "\n".join(s for s in CORRECT.splitlines() if "ensures" not in s)]:
            self.assertEqual(prove(code)["status"], "INVALID_CONTRACT")

    def test_no_import(self):
        with tempfile.TemporaryDirectory() as temp:
            marker = Path(temp) / "executed"
            report = prove(f"open({str(marker)!r}, 'w')\n" + CORRECT)
            self.assertEqual(report["status"], "UNSUPPORTED")
            self.assertFalse(marker.exists())

    def test_check_without_solver(self):
        result = subprocess.check_output([CLI, "check", ROOT / "examples/invalid.py",
                                          "--timeout-ms", "0"])
        self.assertEqual(json.loads(result)["status"], "CHECKED")

    def test_directory_check(self):
        proc = subprocess.run([CLI, "check", ROOT / "examples"], capture_output=True)
        self.assertEqual(proc.returncode, 1)
        reports = json.loads(proc.stdout)["files"]
        statuses = {Path(r["file"]).stem: r["status"] for r in reports}
        self.assertEqual(statuses["call"], "UNSUPPORTED")
        self.assertEqual(statuses["rounding"], "CHECKED")


BRANCHES = (ROOT / "examples/branches.py").read_text()
HEADER = "".join(CORRECT.splitlines(keepends=True)[:7])


class ControlFlowTests(unittest.TestCase):
    def test_valid_calls_and_early_returns(self):
        report = prove(BRANCHES)
        self.assertEqual(report["status"], "PROVED", report)
        self.assertEqual(len(report["properties"]), 7)
        for rate in (0, 1, 10, 99, 100):
            fee = 101 * rate // 100
            self.assertEqual(replay("branches", 101, rate), [101 - fee, fee])

    def test_early_return_witness(self):
        report = prove((ROOT / "examples/bad_branch.py").read_text())
        item = report["properties"]["conservation"]
        self.assertEqual(item["status"], "DISPROVED")
        self.assertTrue(item["path"][0]["taken"])
        self.assertEqual(report["location"]["line"], 18)
        self.assertEqual(item["input"]["rate"], 0)
        self.assertEqual(replay("bad_branch", **item["input"]), item["result"])

    def test_call_precondition_at_actual_site(self):
        report = prove((ROOT / "examples/bad_call.py").read_text())
        self.assertEqual(report["status"], "DISPROVED")
        item = report["properties"]["commission.requires.3@19"]
        self.assertFalse(item["path"][0]["taken"])
        self.assertEqual(item["path"][1], {"line": 19, "call": "commission"})
        self.assertEqual(report["location"]["line"], 19)
        self.assertEqual(item["arguments"]["percent"], 0)
        self.assertEqual(item["input"]["rate"], 0)
        self.assertNotIn("fee", report["properties"])

    def test_false_helper_guarantee(self):
        report = prove(BRANCHES.replace("return total\n", "return total - 1\n"))
        item = report["properties"]["commission.exact@19"]
        self.assertEqual(item["status"], "DISPROVED")
        self.assertEqual(item["input"]["rate"], 100)
        self.assertEqual(item["result"], item["input"]["amount"] - 1)

    def test_nested_argument_and_rebinding(self):
        helper = """def decrement(n: int) -> int:
    #@ requires n > 0
    return n - 1

"""
        report = prove(helper + BRANCHES.replace("commission(amount, rate)",
                                                "commission(amount, decrement(rate))"))
        self.assertEqual(report["status"], "DISPROVED", report)
        item = next(p for p in report["properties"].values() if p["status"] == "DISPROVED")
        self.assertEqual(item["arguments"]["percent"], 0)
        self.assertEqual(item["input"]["rate"], 1)

    def test_elif_join_and_floor(self):
        code = HEADER + """    if 0 < rate < 100:
        fee = amount * rate // 100
    elif rate == 100:
        fee = amount
    else:
        fee = -1 // 2 + 1
    return amount - fee, fee
"""
        self.assertEqual(prove(code)["status"], "PROVED")
        report = prove(code.replace("fee = amount\n", "fee = 0\n"))
        self.assertEqual(report["properties"]["fee"]["input"]["rate"], 100)

    def test_fallthrough(self):
        code = HEADER + """    if rate > 0:
        fee = amount * rate // 100
        return amount - fee, fee
"""
        report = prove(code)
        item = report["properties"]["split_payment.missing_return"]
        self.assertEqual(item["status"], "DISPROVED")
        self.assertEqual(item["input"]["rate"], 0)
        self.assertEqual(prove(code.replace("rate > 0", "rate >= 0"))["status"], "PROVED")

    def test_tuple_helper_and_unpacking(self):
        helper = """def parts(total: int, fee: int) -> tuple[int, int]:
    #@ requires 0 <= fee <= total
    #@ ensures sum: result[0] + result[1] == total
    return total - fee, fee

"""
        code = helper + HEADER + """    a, b = parts(amount, amount * rate // 100)
    return a, b
"""
        self.assertEqual(prove(code)["status"], "PROVED")

    def test_unsupported_never_passes(self):
        for source in [
            "@unknown\n" + BRANCHES,
            BRANCHES + "\ncommission = replacement\n",
            BRANCHES + "\ndef commission(n: int) -> int:\n    return n\n",
            BRANCHES + "    commission = 0\n",
            BRANCHES.replace("commission(amount, rate)", "other(amount, rate)"),
            BRANCHES.replace("return total\n", "return commission(total, percent)\n"),
            BRANCHES.replace("return total\n", "return total // 0\n"),
            BRANCHES.replace("return total\n", "return total // -1\n"),
        ]:
            with self.subTest(source=source):
                self.assertEqual(prove(source)["status"], "UNSUPPORTED")


class MergedBranchTests(unittest.TestCase):
    def test_multi_step_join_and_trace(self):
        source = (ROOT / "benches/tiered.py").read_text()
        self.assertEqual(prove(source)["status"], "PROVED")
        for constraint, decisions, value in [
            ("result[1] <= 9", [True] * 4, 10),
            ("result[1] != 2", [False, True, False, False], 2),
            ("result[1] > 0", [False] * 4, 0),
        ]:
            with self.subTest(constraint=constraint):
                report = prove(source.replace("result[1] <= 10", constraint))
                item = report["properties"]["cap"]
                self.assertEqual(item["status"], "DISPROVED")
                self.assertEqual([s["taken"] for s in item["path"][:-1]], decisions)
                self.assertEqual(item["result"], [item["input"]["amount"] - value, value])

    def test_both_arms_read_original_state(self):
        code = HEADER + """    if rate == 0:
        amount, fee = amount, 0
    else:
        fee = amount * rate // 100
        amount = amount - fee
    return amount, fee
"""
        self.assertEqual(prove(code)["status"], "PROVED")
        report = prove(code.replace("amount - fee", "amount - fee - 1"))
        item = report["properties"]["conservation"]
        self.assertFalse(item["path"][0]["taken"])
        self.assertGreater(item["input"]["rate"], 0)

    def test_join_before_call(self):
        source = BRANCHES.replace("    if rate == 0:\n        return amount, 0",
                                  "    if rate == 100:\n        rate = 0")
        item = prove(source)["properties"]["commission.requires.3@19"]
        self.assertEqual(item["status"], "DISPROVED")
        self.assertEqual(item["arguments"]["percent"], 0)
        self.assertEqual(item["path"][0]["taken"], item["input"]["rate"] == 100)

    def test_maybe_unbound_name_is_not_assumed_defined(self):
        code = HEADER + """    if rate > 0:
        fee = amount * rate // 100
    return amount - fee, fee
"""
        self.assertEqual(prove(code)["status"], "UNSUPPORTED")
