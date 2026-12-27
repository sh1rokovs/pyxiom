"""Shared database setup and an independent arithmetic reference."""

import json
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from benches.django_api.runner import ROOT, serve


@dataclass(frozen=True)
class Account:
    id: int
    cookie: str = field(repr=False)

    @property
    def headers(self) -> dict[str, str]:
        return {"Cookie": f"sessionid={self.cookie}"}

    @property
    def url(self) -> str:
        return f"/customers/{self.id}/statement"


class Shop:
    def __init__(self, env: dict[str, str], project: str):
        self.env = dict(env, PYXIOM_SHOP=project)
        result = subprocess.check_output(
            [sys.executable, "-m", "benches.commerce.seed"], cwd=ROOT, env=self.env
        )
        self.users = [Account(**data) for data in json.loads(result)]

    def server(self, stack: str, wrapper: Path | None) -> Any:
        return serve(stack, wrapper, module="benches.commerce.server", env=self.env)

    def expected(self, index: int, size: int) -> dict[str, int]:
        total = fees = 0
        for i in range(size):
            cents = 1 + (104729 * i + index * 61) % 1000003
            whole, fraction = divmod(cents * (3 if cents < 50000 else 2), 100)
            total += cents
            fees += whole + (fraction >= 50)
        return dict(
            customer=self.users[index].id, orders=size, net_cents=total - fees, fee_cents=fees
        )
