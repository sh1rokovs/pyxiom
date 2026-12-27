"""Exercise Django's real ASGI dispatch and rendering over loopback HTTP."""

import asyncio
import tempfile
import unittest
from pathlib import Path

import httpx

from benches.django_api.runner import build_wrapper, serve


def reference(batch: int, size: int) -> list[int]:
    """Compute each half-up fee independently of the generated payment module."""
    total = commission = 0
    for i in range(size):
        amount = 1 + (104729 * i + batch * 61) % 1000003
        rate = (37 * i + batch) % 101
        fee, remainder = divmod(amount * rate, 100)
        commission += fee + (remainder >= 50)
        total += amount
    return [total - commission, commission]


class DjangoSettlement(unittest.IsolatedAsyncioTestCase):
    wrapper: Path

    @classmethod
    def setUpClass(cls) -> None:
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.wrapper = build_wrapper(Path(tmp.name) / "build")

    async def check_stack(self, stack: str) -> None:
        cases = [(i, size) for i in range(16) for size in (1, 257, 4096)]
        expected = [reference(*case) for case in cases]
        for wrapper in (None, self.wrapper):
            with self.subTest(stack=stack, kernel="pyxiom" if wrapper else "python"):
                async with (
                    serve(stack, wrapper) as server,
                    httpx.AsyncClient(
                        base_url=f"http://127.0.0.1:{server.port}",
                        limits=httpx.Limits(max_connections=8),
                        timeout=15,
                        trust_env=False,
                    ) as client,
                ):
                    responses = await asyncio.gather(
                        *(
                            client.get("/settle", params={"batch": batch, "size": size})
                            for batch, size in cases
                        )
                    )
                    for response, result in zip(responses, expected, strict=True):
                        self.assertEqual(response.status_code, 200, response.text)
                        self.assertEqual(
                            response.headers["content-type"].split(";")[0], "application/json"
                        )
                        self.assertEqual(response.json(), result, str(response.url))

                    for query in (
                        "",
                        "batch=0",
                        "size=1",
                        "batch=x&size=1",
                        "batch=0&size=1.5",
                        "batch=-1&size=1",
                        "batch=16&size=1",
                        "batch=0&size=0",
                        "batch=0&size=4097",
                    ):
                        invalid = await client.get("/settle?" + query)
                        self.assertEqual(invalid.status_code, 400, query)
                        self.assertEqual(invalid.json(), {"error": "invalid batch or size"})
                    post = await client.post("/settle?batch=0&size=1")
                    self.assertEqual(post.status_code, 405)

    async def test_async_drf(self) -> None:
        await self.check_stack("async-drf")

    async def test_sync_drf(self) -> None:
        await self.check_stack("sync-drf")

    async def test_django_without_drf(self) -> None:
        await self.check_stack("django")
