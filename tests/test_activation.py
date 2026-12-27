import json
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.support import CLI, NATIVE_MODULE, ROOT, create_test_link

SERVICE = ROOT / "benches/accelerate/service"


class ActivationTests(unittest.TestCase):
    root: Path
    caller: Path
    kernel: Path
    wrapper: Path
    library: Path
    manifest: Path
    approval: str
    original_mode: int
    snapshot: dict[Path, bytes]

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        src = cls.root / "src"
        src.mkdir()
        cls.caller = src / "settlement.py"
        cls.kernel = src / "payments.py"
        cls.caller.write_bytes(
            (SERVICE / cls.caller.name).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        )
        cls.kernel.write_bytes((SERVICE / cls.kernel.name).read_bytes().split(b"def refund")[0])
        cls.caller.chmod(0o640)
        cls.original_mode = stat.S_IMODE(cls.caller.stat().st_mode)
        report = subprocess.check_output([CLI, "accelerate", src, "--out", cls.root / "build"])
        item = json.loads(report)["results"][0]["aggregations"]["accepted"][0]
        cls.approval = item["activation"]["id"]
        cls.manifest = Path(item["activation"]["manifest"])
        cls.wrapper = Path(item["output"])
        cls.library = cls.wrapper.parent / "native" / NATIVE_MODULE
        cls.snapshot = {
            p: p.read_bytes()
            for p in (cls.caller, cls.kernel, cls.wrapper, cls.library, cls.manifest)
        }

    def tearDown(self):
        for file, data in self.snapshot.items():
            if file.is_symlink():
                file.unlink()
            file.write_bytes(data)

    def change(self, rollback=False, ok=True, approval=None, shadow=False, rollout=False):
        flag = "--id" if rollback else "--approve"
        action = "rollback" if rollback else "activate"
        before = self.caller.read_bytes()
        proc = subprocess.run(
            [
                CLI,
                action,
                self.manifest,
                flag,
                approval or self.approval,
                *(["--shadow"] if shadow else []),
                *(["--rollout"] if rollout else []),
            ],
            capture_output=True,
            cwd=self.root,
        )
        self.assertEqual(proc.returncode, 0 if ok else 2, proc.stdout + proc.stderr)
        if not ok:
            self.assertEqual(self.caller.read_bytes(), before)
        else:
            self.assertEqual(
                json.loads(proc.stdout)["status"],
                "ROLLED_BACK" if rollback else "ACTIVATED",
            )

    def check_import(self, active, result=(90, 10)):
        script = """
import json
from settlement import settle_rows
print(json.dumps([hasattr(settle_rows,'__wrapped__'), settle_rows([(100,10)]),
                  settle_rows(iter([(100,10)])), settle_rows.__module__]))
"""
        out = subprocess.check_output([sys.executable, "-B", "-c", script], cwd=self.caller.parent)
        self.assertEqual(json.loads(out), [active, list(result), list(result), "settlement"])

    def test_approval_and_roundtrip(self):
        self.check_import(False)
        self.change(ok=False, approval="0" * 64)
        self.change()
        self.check_import(True)
        self.change(ok=False)
        self.change(rollback=True, ok=False, approval="bad")
        self.change(rollback=True)
        self.check_import(False)
        self.assertEqual(self.caller.read_bytes(), self.snapshot[self.caller])
        self.assertEqual(stat.S_IMODE(self.caller.stat().st_mode), self.original_mode)
        self.change(rollback=True, ok=False)

    def test_stale_files_before_apply(self):
        for path, data in self.snapshot.items():
            with self.subTest(path=path):
                path.write_bytes(data + b" ")
                self.change(ok=False)
                path.write_bytes(data)

    def test_refuse_symlink_before_apply(self):
        self.caller.unlink()
        create_test_link(self.caller, self.kernel)
        self.change(ok=False)

    def test_runtime_guards_and_missing_build(self):
        self.change()
        for path in (self.library, self.wrapper, self.kernel):
            with self.subTest(path=path):
                path.write_bytes(self.snapshot[path] + b"\n")
                self.check_import(False)
                path.write_bytes(self.snapshot[path])
        self.kernel.write_bytes(
            self.snapshot[self.kernel].replace(b"return payout, fee", b"return fee, payout")
        )
        self.check_import(False, (10, 90))
        self.library.unlink()
        self.wrapper.unlink()
        self.change(rollback=True)
        self.assertEqual(self.caller.read_bytes(), self.snapshot[self.caller])

    def test_abi_mismatch_falls_back_before_loading_extension(self):
        self.change()
        script = """
import importlib.util
import sysconfig
from unittest.mock import patch
with (
    patch.object(sysconfig, "get_config_var", return_value="other-abi"),
    patch.object(importlib.util, "module_from_spec", wraps=importlib.util.module_from_spec) as loader,
):
    import settlement
    assert not hasattr(settlement.settle_rows, "__wrapped__")
    assert settlement.settle_rows([(100,10)]) == [90,10]
    assert all(call.args[0].name != "pyxiom_native" for call in loader.call_args_list)
"""
        subprocess.run([sys.executable, "-B", "-c", script], cwd=self.caller.parent, check=True)

    def test_preserve_user_edits(self):
        self.change()
        self.caller.write_bytes(b"# edited\n" + self.caller.read_bytes() + b"# later\n")
        self.check_import(False)
        self.change(rollback=True)
        self.assertEqual(
            self.caller.read_bytes(),
            b"# edited\n" + self.snapshot[self.caller] + b"# later\n",
        )

    def test_refuse_modified_activation(self):
        self.change()
        self.caller.write_bytes(
            self.caller.read_bytes().replace(b"import functools", b"import functools  ")
        )
        self.change(rollback=True, ok=False)

    def shadow_run(self, script):
        setup = """
from settlement import settle_rows as run
from inspect import getclosurevars
status = run.pyxiom_shadow
candidate = getclosurevars(run).nonlocals['candidate']
"""
        proc = subprocess.run(
            [sys.executable, "-B", "-c", setup + script],
            capture_output=True,
            text=True,
            cwd=self.caller.parent,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stderr

    def test_shadow_counts_and_rollback(self):
        self.change(shadow=True)
        self.shadow_run("""
from concurrent.futures import ThreadPoolExecutor
assert run(rows=[(100,10)]) == [90,10]
assert run([]) == [0,0]
assert run(iter([(100,10)])) == [90,10]
assert run([(2**80,0)]) == [2**80,0]
try:
    run([(1,2,3)])
except ValueError:
    pass
else:
    raise AssertionError('lost Python exception')
with ThreadPoolExecutor(max_workers=4) as pool:
    assert list(pool.map(run, [[(100,10)]] * 100)) == [[90,10]] * 100
assert status() == dict(enabled=True, matched=102, skipped=3, reason=None), status()
status()['enabled'] = False
assert status()['enabled']
""")
        self.change(rollback=True)
        self.assertEqual(self.caller.read_bytes(), self.snapshot[self.caller])

    def test_shadow_disable_on_wrong_result_or_error(self):
        self.change(shadow=True)
        for faulty, reason in (
            ("return (1, 2)", "mismatch"),
            ("return (True, 0)", "mismatch"),
            ("raise ValueError('private 92371')", "native_error"),
        ):
            with self.subTest(faulty=faulty):
                stderr = self.shadow_run(f"""
calls = []
def fault(rows):
    calls.append(rows)
    {faulty}
candidate.__globals__['_px_try'] = fault
assert run([(1,0)]) == [1,0]
assert run([(92371,0)]) == [92371,0]
assert len(calls) == 1
assert status() == dict(enabled=False, matched=0, skipped=0, reason='{reason}')
""")
                self.assertIn(reason, stderr)
                self.assertNotIn("92371", stderr)
                self.assertEqual(stderr.count("Pyxiom disabled"), 1)
        self.change(rollback=True)

    def test_shadow_stale_build_and_legacy_plan(self):
        self.change(shadow=True)
        self.wrapper.unlink()
        self.check_import(False)
        self.change(rollback=True)
        self.wrapper.write_bytes(self.snapshot[self.wrapper])
        import hashlib

        legacy = json.loads(self.manifest.read_text())
        del legacy["shadow_patch"]
        self.manifest.write_text(json.dumps(legacy))
        approval = hashlib.sha256(self.manifest.read_bytes()).hexdigest()
        self.change(shadow=True, approval=approval, ok=False)
        self.change(approval=approval)
        self.check_import(True)
        self.change(rollback=True, approval=approval)

    def test_shared_rollout_progress_and_rollback(self):
        self.change(rollout=True)
        command: list[str | Path] = [CLI, "rollout-status", self.manifest, "--id", self.approval]

        def status():
            return json.loads(subprocess.check_output(command))

        def worker(source):
            return subprocess.Popen(
                [
                    sys.executable,
                    "-B",
                    "-c",
                    "from settlement import settle_rows as run\n" + source,
                ],
                cwd=self.caller.parent,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )

        def finish(proc):
            stdout, stderr = proc.communicate(timeout=20)
            self.assertEqual(proc.returncode, 0, stderr)
            return stdout

        self.assertEqual(status()["stage"], 0)
        finish(worker("assert run([(100,10)]) == [90,10]"))
        self.assertEqual(status()["stages"][0]["calls"], 0)
        workers = [
            worker("for _ in range(500): assert run([(100,10)]*2048) == [184320,20480]")
            for _ in range(2)
        ]
        for proc in workers:
            finish(proc)
        snapshot = status()
        self.assertEqual(snapshot["stage"], 1)
        self.assertEqual(snapshot["stages"][0]["matched"], 1000)
        finish(
            worker("""
for _ in range(50000):
    assert run([(100,10)]*2048) == [184320,20480]
    if run.pyxiom_rollout()['stage'] == 100:
        break
else:
    raise AssertionError(run.pyxiom_rollout())
""")
        )
        snapshot = status()
        self.assertEqual([row["matched"] for row in snapshot["stages"]], [1000, 20, 20, 20, 0])
        finish(
            worker("""
from inspect import getclosurevars
candidate = getclosurevars(run).nonlocals['candidate']
candidate.__globals__['_px_try'] = lambda rows: (False,1)
assert run([(100,10)]*2048) == [184320,20480]
""")
        )
        self.assertEqual(status()["reason"], "mismatch")
        finish(
            worker("""
from inspect import getclosurevars
candidate = getclosurevars(run).nonlocals['candidate']
candidate.__globals__['_px_try'] = lambda rows: (_ for _ in ()).throw(AssertionError())
assert run([(100,10)]*2048) == [184320,20480]
assert run.pyxiom_rollout()["reason"] == "mismatch"
""")
        )
        self.change(rollback=True)
        self.assertEqual(self.caller.read_bytes(), self.snapshot[self.caller])
        self.assertEqual(status()["reason"], "mismatch")
        self.change(rollout=True, ok=False)
