"""Exercise the CLI against two library-backed models and a complete FastAPI route."""

import json
import runpy
import subprocess
import sys
import unittest
from unittest.mock import patch

from django.core.paginator import Paginator
from httpx import ASGITransport, AsyncClient
from more_itertools import divide

from src.python.optimizer import candidates, load
from tests.support import CLI, ROOT, prove

SERVICE = ROOT / "benches/accelerate/service"
PAGES = """def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate < 10
    #@ ensures capacity: result[0] * 10 + rate >= amount
    #@ ensures last: 1 <= result[1] <= 10 + rate
    pages = (amount - rate + 9) // 10
    if pages < 1:
        pages = 1
    return pages, amount - 10 * (pages - 1)
"""
PARTITIONS = """def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires 0 <= amount <= 4096 and 0 <= rate < 4
    #@ ensures balance: amount <= result[0] * 4 + 3 and result[0] * 4 <= amount + 3
    #@ ensures offset: result[1] + result[0] <= amount
    base = amount // 4
    extra = amount - base * 4
    if rate < extra:
        return base + 1, rate * (base + 1)
    return base, rate * base + extra
"""


class LibraryModels(unittest.TestCase):
    def test_django_pagination_with_orphans(self) -> None:
        self.assertEqual(prove(PAGES)["status"], "PROVED")
        model = load(PAGES, "split_payment")
        for size in (1, 9, 10, 11, 12, 19, 20, 21, 99, 100, 101, 1001):
            for orphans in range(10):
                with self.subTest(size=size, orphans=orphans):
                    pages = Paginator(range(size), 10, orphans=orphans)
                    last = pages.num_pages
                    self.assertEqual(model(size, orphans), (last, len(pages.page(last))))

    def test_more_itertools_partition_sizes_and_offsets(self) -> None:
        self.assertEqual(prove(PARTITIONS)["status"], "PROVED")
        model = load(PARTITIONS, "split_payment")
        for size in (*range(18), 99, 100, 101, 4095):
            offset = 0
            for i, part in enumerate(divide(4, range(size))):
                length = len(list(part))
                with self.subTest(size=size, part=i):
                    self.assertEqual(model(size, i), (length, offset))
                offset += length

    def test_partition_counterexample_replays_against_library(self) -> None:
        broken = PARTITIONS.replace("rate < extra", "rate <= extra")
        report = prove(broken)
        self.assertEqual(report["status"], "DISPROVED")
        point = report["properties"]["balance"]["input"]
        size, index = point["amount"], point["rate"]
        # The extra element at an exact multiple of four violates balance.
        expected = len(list(divide(4, range(size))[index]))
        self.assertNotEqual(load(broken, "split_payment")(size, index)[0], expected)


class FastApiService(unittest.IsolatedAsyncioTestCase):
    async def test_settlement_before_and_after_optimization(self) -> None:
        source = SERVICE / "payments.py"
        report = json.loads(subprocess.check_output([CLI, "optimize", source]))
        self.assertEqual(report["trials"][0]["proof"], "EQUIVALENT")
        candidate = candidates(source.read_text(), "split_payment")["items"][0]
        optimized = load(candidate["source"], "split_payment")

        with patch.object(sys, "path", [str(SERVICE), *sys.path]), patch.dict(sys.modules):
            app = runpy.run_path(str(SERVICE / "app.py"))
        transport = ASGITransport(app=app["app"])
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            for batch, size in ((0, 1), (7, 257), (15, 4096)):
                params = {"batch": batch, "size": size}
                original = await client.get("/settle", params=params)
                self.assertEqual(original.status_code, 200)
                rows = app["DATA"][batch][:size]
                self.assertEqual(sum(original.json()), sum(a for a, _ in rows))
                with patch.dict(app["calculate"].__globals__, split=optimized):
                    result = await client.get("/settle", params=params)
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.json(), original.json())
            for batch, size in ((16, 1), (0, 0), (0, 4097)):
                invalid = await client.get("/settle", params={"batch": batch, "size": size})
                self.assertEqual(invalid.status_code, 422)
