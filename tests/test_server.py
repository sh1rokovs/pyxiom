import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.support import BRANCHES, CLI, CORRECT, ROOT


class ServerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.file = Path(temporary.name) / "payments.py"
        self.file.write_text(BRANCHES)
        self.proc = subprocess.Popen(
            [CLI, "serve"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )
        assert self.proc.stdin is not None and self.proc.stdout is not None
        self.writer, self.reader = self.proc.stdin, self.proc.stdout
        self.addCleanup(self.close)

    def close(self):
        self.writer.close()
        self.assertEqual(self.proc.wait(timeout=5), 0)
        self.reader.close()

    def send(self, line):
        self.writer.write(line + "\n")
        self.writer.flush()
        return json.loads(self.reader.readline())

    def request(self, method="verify_changes", **kwargs):
        return self.send(json.dumps(dict(method=method, file=str(self.file), **kwargs)))

    def compare_full(self, batch):
        full = self.request(full=True)
        self.assertEqual(full["cached"], [])
        self.assertEqual(full["status"], batch["status"])
        for r in (full, batch):
            for item in r["reports"].values():
                item.pop("cache_hit", None)
        self.assertEqual(full["reports"], batch["reports"])

    def test_transitive_changes_and_contract(self):
        nested = """def inner(x: int, y: int) -> int:
    #@ requires y > 0
    return x * y // 100

""" + BRANCHES.replace("total * percent // 100\n\n", "inner(total, percent)\n\n")
        source = nested + "\n\n" + CORRECT.replace("split_payment", "other")
        self.file.write_text(source)
        first = self.request()
        self.assertEqual(first["checked"], ["other", "split_payment"])
        self.assertEqual(first["reports"]["split_payment"]["dependencies"], ["commission", "inner"])
        self.assertEqual(self.request()["checked"], [])
        for edit in (source.replace("y > 0", "y > 1"), source.replace("x * y", "x + y"), source):
            self.file.write_text(edit)
            result = self.request()
            self.assertEqual(result["checked"], ["split_payment"])
            self.assertEqual(result["cached"], ["other"])
            self.assertEqual(result["status"], "PROVED" if edit == source else "DISPROVED")
            self.compare_full(result)

    def test_moved_lines_and_relocated_call_keys(self):
        self.request()
        self.file.write_text("\n" + BRANCHES.replace("def split_payment", "\n\ndef split_payment"))
        result = self.request()
        self.assertEqual(result["cached"], ["split_payment"])
        self.assertIn("commission.requires.4@22", result["reports"]["split_payment"]["properties"])
        self.compare_full(result)

    def test_counterexample_reuse_and_repair(self):
        broken = (ROOT / "examples/bad_branch.py").read_text()
        self.file.write_text(broken)
        first = self.request("prove")
        self.assertEqual(first["status"], "DISPROVED")
        self.assertFalse(first["cache_hit"])
        hit = self.request("prove")
        self.assertTrue(hit["cache_hit"])
        self.assertEqual(hit["properties"], first["properties"])
        self.file.write_text("\n" + broken)
        moved = self.request("prove")
        self.assertFalse(moved["cache_hit"])
        self.assertEqual(moved["location"]["line"], 19)
        self.file.write_text(BRANCHES)
        self.assertEqual(self.request("prove")["status"], "PROVED")

    def test_timeout_and_protocol_recovery(self):
        self.assertEqual(self.send("{")["status"], "ERROR")
        self.assertEqual(self.request("prove", timeot_ms=0)["status"], "ERROR")
        self.assertEqual(self.request("prove")["status"], "PROVED")
        for _ in range(2):
            result = self.request("prove", timeout_ms=0)
            self.assertEqual(result["status"], "TIMEOUT")
            self.assertFalse(result["cache_hit"])
        self.assertEqual(self.request("prove")["status"], "PROVED")
        self.assertTrue(self.request("prove")["cache_hit"])
        self.assertFalse(self.request("prove", full=True)["cache_hit"])

    def test_removed_and_missing_targets(self):
        self.file.write_text(BRANCHES + "\n\n" + CORRECT.replace("split_payment", "other"))
        self.request()
        self.file.write_text(BRANCHES)
        self.assertEqual(self.request()["removed"], ["other"])
        self.assertEqual(self.request(functions=["other"])["status"], "UNSUPPORTED")
        self.file.write_text("")
        result = self.request()
        self.assertEqual(result["status"], "ERROR")
        self.assertEqual(result["removed"], ["split_payment"])

    def test_module_revalidated_before_cache(self):
        self.request()
        for code in (
            "@unknown\n" + BRANCHES,
            BRANCHES + "\ncommission = 0\n",
            BRANCHES + "\n    x = yield 1\n",
            BRANCHES + "\n    return (commission := 0), rate\n",
            BRANCHES[BRANCHES.index("def split_payment") :],
        ):
            self.file.write_text(code)
            self.assertEqual(self.request()["status"], "UNSUPPORTED")
        self.file.unlink()
        self.assertEqual(self.request()["status"], "ERROR")
