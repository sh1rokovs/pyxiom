"""Check both implementations, real database sessions and customer isolation over HTTP."""

import asyncio
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path

import httpx
import psycopg
from psycopg import sql

from benches.commerce.database import PROJECTS, cluster
from benches.commerce.workload import Shop
from benches.django_api.runner import build_wrapper


class OrderStatements(unittest.IsolatedAsyncioTestCase):
    shops: dict[str, Shop]
    wrapper: Path

    @classmethod
    def setUpClass(cls) -> None:
        resources = ExitStack()
        cls.addClassCleanup(resources.close)
        tmp = resources.enter_context(tempfile.TemporaryDirectory())
        cls.wrapper = build_wrapper(Path(tmp) / "build")
        env = resources.enter_context(cluster())
        cls.shops = {name: Shop(env, name) for name in PROJECTS}

    async def verify(self, project: str, stack: str) -> None:
        shop = self.shops[project]
        alice, bob = shop.users
        cases = [(user, n) for user in range(2) for n in (1, 17, 256, 4096)]
        expected = [shop.expected(user, n) for user, n in cases]
        for wrapper in (None, self.wrapper):
            with self.subTest(kernel="pyxiom" if wrapper else "python"):
                async with (
                    shop.server(stack, wrapper) as server,
                    httpx.AsyncClient(
                        base_url=f"http://127.0.0.1:{server.port}", trust_env=False, timeout=20
                    ) as client,
                ):
                    replies = await asyncio.gather(
                        *(
                            client.get(
                                shop.users[i].url,
                                headers=shop.users[i].headers,
                                params={"limit": n},
                            )
                            for i, n in cases
                        )
                    )
                    for response, body in zip(replies, expected, strict=True):
                        self.assertEqual(response.status_code, 200, response.text)
                        self.assertEqual(response.json(), body)
                    for limit in ("0", "4097", "bad", ""):
                        response = await client.get(
                            alice.url, params={"limit": limit}, headers=alice.headers
                        )
                        self.assertEqual(response.status_code, 400)
                    for headers in ({}, bob.headers):
                        response = await client.get(alice.url, headers=headers, params={"limit": 1})
                        self.assertEqual(response.status_code, 403)
                        self.assertNotIn("net_cents", response.text)

                    # Change persisted state without restarting the application.
                    with psycopg.connect(
                        host="127.0.0.1",
                        port=int(shop.env["PYXIOM_DB_PORT"]),
                        user="shop",
                        password=shop.env["PYXIOM_DB_PASSWORD"],
                        dbname=project,
                        autocommit=True,
                    ) as db:
                        # Cancel the first order in PostgreSQL. The next request must
                        # reflect the second completed order without reseeding.
                        table = "order_order" if project == "oscar" else "salesmanorders_order"
                        change = sql.SQL(
                            "UPDATE {0} SET status = %s WHERE id = (SELECT min(id) FROM {0} "
                            "WHERE user_id = %s AND status = 'COMPLETED') RETURNING id"
                        ).format(sql.Identifier(table))
                        changed = db.execute(change, ("CANCELLED", alice.id)).fetchone()
                        assert changed is not None
                        try:
                            result = await client.get(
                                alice.url, headers=alice.headers, params={"limit": 1}
                            )
                            second = shop.expected(0, 2)
                            first = shop.expected(0, 1)
                            for key in ("net_cents", "fee_cents"):
                                second[key] -= first[key]
                            second["orders"] = 1
                            self.assertEqual(result.status_code, 200)
                            self.assertEqual(result.json(), second)
                        finally:
                            db.execute(
                                sql.SQL("UPDATE {} SET status='COMPLETED' WHERE id=%s").format(
                                    sql.Identifier(table)
                                ),
                                changed,
                            )

                        update = (
                            "UPDATE django_session SET expire_date=now()+interval '1 day' * %s "
                            "WHERE session_key=%s"
                        )
                        try:
                            db.execute(update, (-1, alice.cookie))
                            denied = await client.get(
                                alice.url, headers=alice.headers, params={"limit": 1}
                            )
                            self.assertEqual(denied.status_code, 403)
                        finally:
                            db.execute(update, (1, alice.cookie))
                        restored = await client.get(
                            alice.url, headers=alice.headers, params={"limit": 1}
                        )
                        self.assertEqual(restored.status_code, 200)
                        self.assertEqual(restored.json(), expected[0])

    async def test_oscar_async_drf(self) -> None:
        await self.verify("oscar", "async-drf")

    async def test_oscar_sync_drf(self) -> None:
        await self.verify("oscar", "sync-drf")

    async def test_oscar_django(self) -> None:
        await self.verify("oscar", "django")

    async def test_salesman_async_drf(self) -> None:
        await self.verify("salesman", "async-drf")

    async def test_salesman_sync_drf(self) -> None:
        await self.verify("salesman", "sync-drf")

    async def test_salesman_django(self) -> None:
        await self.verify("salesman", "django")
