"""Replay the generated tests against completed repairs, not the initial buggy tasks."""

import hashlib
import json
import runpy
import sys
import unittest
from types import ModuleType
from unittest.mock import patch

from tests.support import ROOT


def load_tests(
    loader: unittest.TestLoader, suite: unittest.TestSuite, pattern: str | None
) -> unittest.TestSuite:
    for version, arm in (("repair_v5", "saved"), ("repair_v6", "rules"), ("repair_v7", "git")):
        report = ROOT / "reports" / version
        manifest = json.loads((report / "manifest.json").read_bytes())
        replay = unittest.TestSuite()
        for case, entry in manifest.items():
            folder = ROOT / "tests" / "fixtures" / "repair" / case
            for name, digest in entry["files"].items():
                data = (folder / name).read_bytes().replace(b"\r\n", b"\n")
                if hashlib.sha256(data).hexdigest() != digest:
                    raise ValueError(f"Fixture changed: {folder / name}")
            if not entry["count"]:
                continue
            payments = ModuleType("payments")
            payments.__dict__.update(runpy.run_path(str(report / arm / f"{case}.py")))
            with patch.dict(sys.modules, payments=payments):
                tests = runpy.run_path(
                    str(folder / "test_pyxiom_payments_split_payment.py"),
                    run_name=f"{version}.{arm}.case_{case}",
                )
            replay.addTests(loader.loadTestsFromTestCase(tests["ConfirmedPayments"]))
        if replay.countTestCases() != 71:
            raise ValueError(f"Expected 71 confirmed answers for {version}")
        suite.addTests(replay)
    return suite
