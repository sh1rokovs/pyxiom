"""One local ASGI application. The plain Django process never imports DRF."""

import argparse
import os
import runpy
import sys
from pathlib import Path
from socket import socket
from typing import Any

import uvicorn
from asgiref.sync import iscoroutinefunction
from django.conf import settings
from django.core.asgi import get_asgi_application
from django.http import HttpRequest, JsonResponse, QueryDict
from django.urls import path
from django.views.decorators.http import require_GET

from .runner import SERVICE, STACKS

DATA = [
    [(1 + (104729 * i + seed * 61) % 1000003, (37 * i + seed) % 101) for i in range(4096)]
    for seed in range(16)
]


def make_view(stack: str, wrapper: Path | None) -> Any:
    if wrapper is None:
        sys.path.insert(0, str(SERVICE))
        module = runpy.run_path(str(SERVICE / "settlement.py"))
    else:
        module = runpy.run_path(str(wrapper))
        # Verify the generated extension really handles both measured sizes.
        for rows in DATA:
            for size in (1, 4096):
                if module["_px_try"](rows[:size]) is None:
                    raise RuntimeError("Native kernel declined benchmark input")
    settle = module["settle_rows"]

    def calculate(query: QueryDict) -> tuple[list[int] | dict[str, str], int]:
        try:
            batch = int(query.get("batch", ""))
            size = int(query.get("size", ""))
            if not (0 <= batch < len(DATA) and 1 <= size <= 4096):
                raise ValueError
        except ValueError:
            return {"error": "invalid batch or size"}, 400
        return settle(DATA[batch][:size]), 200

    if stack == "django":

        @require_GET
        def plain(request: HttpRequest) -> JsonResponse:
            data, status = calculate(request.GET)
            return JsonResponse(data, safe=False, status=status)

        return plain

    from rest_framework.request import Request
    from rest_framework.response import Response

    if stack == "async-drf":
        from adrf.views import APIView as AsyncAPIView  # type: ignore[import-untyped]

        class AsyncSettlement(AsyncAPIView):
            async def get(self, request: Request) -> Response:
                data, status = calculate(request.query_params)
                return Response(data, status=status)

        return AsyncSettlement.as_view()

    from rest_framework.views import APIView

    class SyncSettlement(APIView):
        def get(self, request: Request) -> Response:
            data, status = calculate(request.query_params)
            return Response(data, status=status)

    return SyncSettlement.as_view()


class LocalServer(uvicorn.Server):
    async def startup(self, sockets: list[socket] | None = None) -> None:
        await super().startup(sockets)
        if self.started:
            print(os.getpid(), self.servers[0].sockets[0].getsockname()[1], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stack", choices=STACKS)
    parser.add_argument("wrapper", type=Path, nargs="?")
    args = parser.parse_args()
    settings.configure(
        ALLOWED_HOSTS=["127.0.0.1"],
        ROOT_URLCONF=__name__,
        INSTALLED_APPS=[] if args.stack == "django" else ["rest_framework"],
        REST_FRAMEWORK={
            "UNAUTHENTICATED_USER": None,
            "DEFAULT_AUTHENTICATION_CLASSES": [],
            "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
        },
    )
    app = get_asgi_application()
    view = make_view(args.stack, args.wrapper)
    if iscoroutinefunction(view) != (args.stack == "async-drf"):
        raise RuntimeError("Unexpected Django dispatch mode")
    if args.stack == "django" and "rest_framework" in sys.modules:
        raise RuntimeError("DRF imported by plain Django")
    urlpatterns = [path("settle", view)]
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=0,
        access_log=False,
        log_level="error",
        loop="asyncio",
        http="h11",
        lifespan="off",
    )
    LocalServer(config).run()
