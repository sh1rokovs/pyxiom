"""Run one stack against a migrated project with a single local ASGI worker."""

import argparse
import os
import sys

from asgiref.sync import iscoroutinefunction
from django.core.asgi import get_asgi_application

from benches.django_api.runner import STACKS, run_local


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("stack", choices=STACKS)
    parser.add_argument("wrapper", nargs="?")
    args = parser.parse_args()
    os.environ["PYXIOM_STACK"] = args.stack
    os.environ["PYXIOM_WRAPPER"] = args.wrapper or ""
    app = get_asgi_application()
    from .views import view

    if iscoroutinefunction(view) != (args.stack == "async-drf"):
        raise RuntimeError("Unexpected dispatch mode")
    if args.stack == "django" and "rest_framework" in sys.modules:
        raise RuntimeError("DRF imported by plain Django")
    run_local(app)


if __name__ == "__main__":
    main()
