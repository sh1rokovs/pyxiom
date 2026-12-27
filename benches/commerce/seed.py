"""Migrate both upstream order schemas and create database-backed customer sessions."""

import json
import secrets
from decimal import Decimal

import django
from django.apps import apps
from django.conf import settings
from django.core.management import call_command
from django.db import connection
from django.test import Client
from django.utils.timezone import now


def seed() -> list[dict[str, str | int]]:
    django.setup()
    from django.contrib.auth.models import User

    call_command("migrate", interactive=False, verbosity=0)
    order = apps.get_model(settings.ORDER_MODEL)
    users = []
    timestamp = now()
    for customer in range(2):
        username = f"customer{customer}"
        password = secrets.token_urlsafe(24)
        user = User.objects.create_user(username=username, password=password)
        client = Client()
        if not client.login(username=username, password=password):
            raise RuntimeError("Login failed")
        users.append(dict(id=user.pk, cookie=client.cookies[settings.SESSION_COOKIE_NAME].value))
    orders = []
    for i in range(4096):
        for customer, account in enumerate(users):
            cents = 1 + (104729 * i + customer * 61) % 1000003
            total = Decimal(cents) / 100
            for status in ["CANCELLED", "COMPLETED"] if i % 16 == 0 else ["COMPLETED"]:
                ref = f"{customer}-{i}-{status}"
                if settings.PROJECT == "oscar":
                    fields = dict(
                        number=ref,
                        total_incl_tax=total,
                        total_excl_tax=total,
                        date_placed=timestamp,
                        currency="USD",
                    )
                else:
                    fields = dict(ref=ref, total=total, subtotal=total)
                orders.append(order(user_id=account["id"], status=status, **fields))
    order.objects.bulk_create(orders, batch_size=500)
    with connection.cursor() as cursor:
        cursor.execute("ANALYZE")
    return users


if __name__ == "__main__":
    print(json.dumps(seed()))
