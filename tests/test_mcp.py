import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

from tests.support import BRANCHES, CLI, ROOT, create_test_link


class McpTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "sample.py"
        self.file.write_text(BRANCHES)
        self.proc = subprocess.Popen(
            [CLI, "mcp", "--root", self.root],
            text=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
        assert self.proc.stdin is not None and self.proc.stdout is not None
        self.writer, self.reader = self.proc.stdin, self.proc.stdout
        self.addCleanup(self.close)
        self.seq = 0
        hello = self.rpc(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"},
            },
        )
        self.assertEqual(hello["result"]["protocolVersion"], "2025-06-18")
        self.writer.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n')

    def close(self):
        self.writer.close()
        self.assertEqual(self.proc.wait(timeout=5), 0)
        self.reader.close()

    def rpc(self, method, params=None):
        self.seq += 1
        req = dict(jsonrpc="2.0", id=self.seq, method=method, params=params or {})
        self.writer.write(json.dumps(req) + "\n")
        self.writer.flush()
        response = json.loads(self.reader.readline())
        self.assertEqual(response["id"], self.seq)
        return response

    def tool(self, name="verify_changes", file="sample.py", **kw):
        return self.rpc("tools/call", dict(name=name, arguments=dict(file=file, **kw)))

    def call(self, *args, **kw):
        result = self.tool(*args, **kw)["result"]
        self.assertFalse(result["isError"], result)
        return json.loads(result["content"][0]["text"])

    def test_discovery_and_errors(self):
        tools = self.rpc("tools/list")["result"]["tools"]
        self.assertEqual(
            {t["name"] for t in tools},
            {
                "compare_behavior",
                "generalize_requirements",
                "prepare_answers",
                "clarify_requirements",
                "test_contracts",
                "get_contracts",
                "get_proof_obligations",
                "get_counterexamples",
                "verify_changes",
            },
        )
        self.assertEqual(self.rpc("unknown")["error"]["code"], -32601)
        self.assertEqual(self.tool("unknown")["error"]["code"], -32602)
        self.assertEqual(self.tool("get_contracts", full=True)["error"]["code"], -32602)
        self.assertEqual(self.rpc("ping")["result"], {})

    def test_generalize_read_only(self):
        raw = (ROOT / "tests/fixtures/repair/02/payments.py").read_bytes()
        self.file.write_bytes(raw)
        report = self.call("generalize_requirements")
        self.assertEqual(report["status"], "REVIEW_REQUIRED")
        self.assertEqual(report["revision"], hashlib.sha256(raw).hexdigest())
        self.assertTrue(self.tool("generalize_requirements", revision="stale")["result"]["isError"])
        self.assertEqual(self.tool("generalize_requirements", write=True)["error"]["code"], -32602)
        self.assertEqual(self.file.read_bytes(), raw)

    def test_contracts_and_obligations(self):
        report = self.call("get_contracts", function="commission")
        self.assertEqual(report["revision"], hashlib.sha256(self.file.read_bytes()).hexdigest())
        conditions = report["functions"]["commission"]["requires"]
        self.assertEqual(conditions[1]["condition"], "1 <= percent <= 100")
        checks = self.call("get_proof_obligations", revision=report["revision"])
        self.assertIn(
            "commission.requires.3@19", {p["id"] for p in checks["functions"]["split_payment"]}
        )

    def test_cached_then_modified(self):
        first = self.call()
        self.assertEqual(first["checked"], ["split_payment"])
        self.assertEqual(self.call()["cached"], ["split_payment"])
        self.assertEqual(self.call(full=True)["checked"], ["split_payment"])
        self.file.write_text((ROOT / "examples/bad_call.py").read_text())
        self.assertTrue(self.tool(revision=first["revision"])["result"]["isError"])
        result = self.call("get_counterexamples")
        self.assertEqual(result["status"], "DISPROVED")
        issue = result["reports"]["split_payment"]["issues"]["commission.requires.3@19"]
        self.assertEqual(issue["arguments"]["percent"], 0)
        self.assertEqual(issue["path"][-1]["line"], 19)

    def test_root_and_file_types(self):
        outside = ROOT / "examples/correct.py"
        (self.root / "note.txt").write_text("hello")
        for path in ("note.txt", str(outside), "not-found.py"):
            self.assertTrue(self.tool(file=path)["result"]["isError"])

    def test_examples_match_cli(self):
        for file in (ROOT / "examples").glob("*.py"):
            with self.subTest(file=file.name):
                self.file.write_bytes(file.read_bytes())
                proc = subprocess.run([CLI, "prove", self.file], capture_output=True)
                cli = json.loads(proc.stdout)
                for detail in (False, True):
                    result = self.call(detail=detail)
                    self.assertEqual(result["status"], cli["status"])
                    if detail and "properties" in cli:
                        props = result["reports"]["split_payment"]["properties"]
                        self.assertEqual(
                            {k: p["status"] for k, p in props.items()},
                            {k: p["status"] for k, p in cli["properties"].items()},
                        )

    def batch(self, **args):
        response = self.rpc("tools/call", {"name": "verify_changes", "arguments": args})["result"]
        self.assertFalse(response["isError"], response)
        return json.loads(response["content"][0]["text"])

    def test_batch_summary_and_revisions(self):
        other = self.root / "b.py"
        other.write_bytes((ROOT / "examples/correct.py").read_bytes())
        files = ["sample.py", "b.py", "sample.py"]
        first = self.batch(files=files)
        self.assertEqual(set(first), {"files", "cached", "revision", "status"})
        self.assertEqual((first["status"], first["files"], first["cached"]), ("PROVED", 2, 0))
        detailed = self.batch(files=files[::-1], detail=True, revision=first["revision"])
        self.assertEqual(detailed["cached"], 2)
        self.assertEqual(detailed["revision"], first["revision"])
        self.assertEqual(
            detailed["reports"]["sample.py"]["reports"]["split_payment"]["status"], "PROVED"
        )
        self.assertEqual(self.batch(files=files, full=True)["cached"], 0)
        other.write_bytes((ROOT / "examples/rounding.py").read_bytes())
        result = self.batch(files=files)
        self.assertEqual(result["cached"], 1)
        self.assertEqual(set(result["issues"]), {"b.py"})
        self.assertEqual(result["status"], "FAILED")
        self.assertIn(
            "conservation", result["issues"]["b.py"]["reports"]["split_payment"]["issues"]
        )
        self.assertNotEqual(result["revision"], first["revision"])
        self.assertTrue(
            self.rpc(
                "tools/call",
                dict(
                    name="verify_changes", arguments=dict(files=files, revision=first["revision"])
                ),
            )["result"]["isError"]
        )

    def test_external_symlinks(self):
        create_test_link(self.root / "external.py", ROOT / "examples/correct.py")
        self.assertTrue(self.tool(file="external.py")["result"]["isError"])
        result = self.batch(files=["external.py", "sample.py"])
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["issues"]["external.py"]["status"], "ERROR")

    def test_batch_all_failures_and_scope(self):
        files = ["absent.py", "sample.py"]
        result = self.batch(files=files, timeout_ms=0)
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(set(result["issues"]), set(files))
        self.assertEqual(result["issues"]["sample.py"]["status"], "TIMEOUT")
        invalid: list[dict[str, object]] = [
            {"files": []},
            {"directory": ".."},
            {"file": "sample.py", "files": files},
            {"base": "no-such-ref"},
            {},
        ]
        for args in invalid:
            response = self.rpc("tools/call", {"name": "verify_changes", "arguments": args})
            self.assertTrue(response["result"]["isError"])

    def test_directory_and_removed_target(self):
        nested = self.root / "nested"
        nested.mkdir()
        self.assertEqual(self.batch(directory="nested")["status"], "NO_CHANGES")
        extra = nested / "extra.py"
        extra.write_text(
            BRANCHES
            + "\n"
            + (ROOT / "examples/correct.py").read_text().replace("split_payment", "other")
        )
        self.assertEqual(self.batch(directory=".")["files"], 2)
        extra.write_text(BRANCHES)
        result = self.batch(directory=".")
        self.assertEqual(result["issues"]["nested/extra.py"]["removed"], ["other"])
        self.assertEqual(result["status"], "FAILED")

    def test_combined_verifies_new_targets_on_current_snapshot(self):
        for args in (["init", "-q"], ["add", "sample.py"], ["commit", "-qm", "base"]):
            subprocess.run(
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
                check=True,
            )
        updated = (
            BRANCHES
            + """
def refund(amount: int, rate: int) -> tuple[int, int]:
    #@ ensures broken: False
    return amount, rate
"""
        )
        self.file.write_text(updated)
        combined = self.call(base="HEAD")
        self.assertEqual(combined["status"], "REVIEW_REQUIRED")
        self.assertEqual(combined["verification"]["status"], "NOT_PROVED")
        self.assertEqual(combined["verification"]["checked"], 2)
        self.assertEqual(combined["verification"]["failures"]["refund"], "DISPROVED")
        self.assertEqual(
            self.call(base="HEAD", function="split_payment")["verification"],
            {"checked": 1, "status": "PROVED"},
        )
        self.file.write_text(updated.replace("broken: False", "first: result[0] == amount"))
        self.assertEqual(self.call(base="HEAD")["verification"], {"checked": 2, "status": "PROVED"})
        self.assertTrue(self.tool(base="HEAD", revision=combined["revision"])["result"]["isError"])

    def test_git_discovery(self):
        def git(*args):
            subprocess.run(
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
                check=True,
                capture_output=True,
            )

        git("init", "-q")
        git("add", "sample.py")
        self.assertEqual(self.batch()["files"], 1)
        (self.root / "removed.py").write_text(BRANCHES)
        (self.root / ".gitignore").write_text("ignored.py\n")
        git("add", ".")
        git("commit", "-qm", "fixture")
        self.assertEqual(self.batch()["status"], "NO_CHANGES")
        baseline = self.call("compare_behavior", base="HEAD")
        self.assertEqual(baseline["status"], "EQUIVALENT")
        self.assertFalse(baseline["cache_hit"])
        combined = self.call("verify_changes", base="HEAD")
        self.assertTrue(combined["cache_hit"])
        self.assertEqual(combined["verification"]["status"], "PROVED")
        self.assertFalse(self.call("compare_behavior", full=True)["cache_hit"])
        self.assertFalse(self.call("compare_behavior", function="split_payment")["cache_hit"])
        self.assertFalse(self.call("compare_behavior", timeout_ms=0)["cache_hit"])
        git("commit", "--allow-empty", "-qm", "new head")
        self.assertFalse(self.call("compare_behavior")["cache_hit"])
        self.assertTrue(self.call("compare_behavior", base="HEAD~1")["cache_hit"])
        self.file.write_text(BRANCHES + "\n")
        self.assertFalse(self.call("compare_behavior")["cache_hit"])
        self.file.write_text(BRANCHES)
        self.assertTrue(self.tool("compare_behavior", revision="stale")["result"]["isError"])
        self.assertTrue(self.tool("compare_behavior", file="../sample.py")["result"]["isError"])
        self.file.write_text(BRANCHES.replace("percent == 100", "percent >= 100"))
        for name in ["staged.py", "new file.py", "ignored.py", "note.txt"]:
            (self.root / name).write_text(BRANCHES)
        git("add", "staged.py")
        (self.root / "removed.py").unlink()
        report = self.batch(detail=True)
        self.assertEqual(
            set(report["reports"]), {"staged.py", "sample.py", "new file.py", "removed.py"}
        )
        self.assertEqual(set(report["issues"]), {"removed.py"})
        git("add", ".")
        git("commit", "-qm", "changes")
        self.assertEqual(self.batch()["status"], "NO_CHANGES")
        self.assertEqual(self.batch(base="HEAD~1")["files"], 4)

    def test_batch_matches_all_examples(self):
        expected = {}
        for path in (ROOT / "examples").glob("*.py"):
            (self.root / path.name).write_bytes(path.read_bytes())
            expected[path.name] = self.call(file=path.name)["status"]
        result = self.batch(files=list(expected), detail=True, full=True)
        self.assertEqual({f: r["status"] for f, r in result["reports"].items()}, expected)
        self.assertEqual(set(result["issues"]), {f for f, s in expected.items() if s != "PROVED"})
        self.assertEqual(result["other_files"], "PROVED")
        self.assertEqual(result["cached"], 0)

    def test_single_success_short_and_detailed(self):
        brief = self.call()
        detail = self.call(detail=True)
        self.assertNotIn("reports", brief)
        self.assertEqual(brief["status"], "PROVED")
        self.assertEqual(brief["revision"], detail["revision"])
        self.assertIn("conservation", detail["reports"]["split_payment"]["properties"])

    def test_mutation_endpoint(self):
        source = (ROOT / "reports/repair/04-control.py").read_bytes()
        self.file.write_bytes(source)
        report = self.call("test_contracts")
        self.assertEqual(report["status"], "GAPS")
        self.assertEqual(report["revision"], hashlib.sha256(source).hexdigest())
        self.assertEqual(self.file.read_bytes(), source)
        self.assertEqual(len(report["mutants"]), report["survived"])

    def test_questions_only_from_proved_differences(self):
        text = (ROOT / "reports/repair_v3/09-mcp.py").read_text(encoding="utf-8")
        source = ("# платёж\r\n" + text.replace("\n", "\r\n")).encode()
        self.file.write_bytes(source)
        # This fixture proves 42 mutants. Its assertions concern witnesses, not
        # the throughput of Z3 on shared runners. Timeout behaviour has its own test.
        result = self.call("clarify_requirements", detail=True, timeout_ms=60_000)
        self.assertEqual(result["skipped"], 0)
        self.assertEqual(result["unresolved"], 0)
        self.assertEqual(result["status"], "GAPS")
        self.assertEqual(result["revision"], hashlib.sha256(source).hexdigest())
        self.assertEqual(self.file.read_bytes(), source)
        survived = [m for m in result["mutants"] if m["status"] == "SURVIVED"]
        self.assertTrue(any(m["from"] == "49" and m["to"] == "50" for m in survived))
        self.assertTrue(0 < len(result["questions"]) <= 5)
        inputs: set[tuple[int, int]] = set()
        for q in result["questions"]:
            point = (q["input"]["amount"], q["input"]["rate"])
            self.assertNotIn(point, inputs)
            inputs.add(point)
            witnesses = [m for m in survived if m["input"] == q["input"]]
            self.assertEqual(q["support"], len(witnesses))
            self.assertEqual(set(q["lines"]), {m["line"] for m in witnesses})
            self.assertEqual(
                {tuple(pair) for pair in q["alternatives"]}, {tuple(m["mutant"]) for m in witnesses}
            )
            self.assertNotIn(q["original"], q["alternatives"])
            for m in witnesses:
                i = m["byte"]
                self.assertEqual(source[i : i + len(m["from"].encode())], m["from"].encode())
                changed = source[:i] + m["to"].encode() + source[i + len(m["from"].encode()) :]
                for code, expected in [(source, q["original"]), (changed, m["mutant"])]:
                    env: dict[str, Any] = {}
                    exec(code, env)
                    self.assertEqual(list(env["split_payment"](*point)), expected)
            self.assertNotIn("simulated_answer", q)
        self.assertTrue(self.tool("clarify_requirements", revision="stale")["result"]["isError"])

    def test_no_questions_for_failed_baseline_or_timeout(self):
        self.file.write_bytes((ROOT / "examples/rounding.py").read_bytes())
        for kw in ({}, {"timeout_ms": 0}):
            report = self.call("clarify_requirements", **kw)
            self.assertEqual(report["status"], "BASELINE_FAILED")
            self.assertEqual(report["questions"], [])
            self.assertNotIn("mutants", report)

    def test_prepare_answers_is_read_only(self):
        data = [{"input": {"amount": 101, "rate": 10}, "answer": [91, 10]}]
        raw = self.file.read_bytes()
        plan = self.call("prepare_answers", answers=data)
        self.assertEqual(plan["status"], "PREPARED")
        self.assertIn("pyxiom_answer_101_10", plan["source"])
        self.assertIn("from sample import split_payment", plan["tests"])
        self.assertEqual(raw, self.file.read_bytes())
        self.assertFalse((self.root / plan["test_file"]).exists())
        self.assertTrue(
            self.tool("prepare_answers", answers=data, revision="wrong")["result"]["isError"]
        )
        data[0]["answer"] = [92, 9]
        self.assertTrue(self.tool("prepare_answers", answers=data)["result"]["isError"])

    def test_discovery_excludes_only_exact_generated_tests(self):
        data = [{"input": {"amount": 101, "rate": 10}, "answer": [91, 10]}]
        plan = self.call("prepare_answers", answers=data)
        self.file.write_bytes(plan["source"].encode())
        tests = self.root / plan["test_file"]
        tests.write_bytes(plan["tests"].replace("\n", "\r\n").encode())
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.assertEqual(self.batch()["files"], 1)
        self.assertEqual(self.batch(directory=".")["files"], 1)
        self.assertEqual(self.batch(files=[tests.name])["status"], "FAILED")
        tests.write_text(plan["tests"] + "# edited\n")
        self.assertEqual(self.batch()["status"], "FAILED")
        self.assertEqual(self.batch(directory=".")["status"], "FAILED")
