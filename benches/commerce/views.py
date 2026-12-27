"""Authenticated order statements. Only the integer aggregation varies between runs."""

import os
import runpy
import sys
from typing import Any

from django import forms
from django.apps import apps
from django.conf import settings
from django.db.models import BigIntegerField, Case, F, Value, When
from django.db.models.functions import Cast
from django.http import HttpRequest, JsonResponse
from django.urls import path
from django.views.decorators.http import require_GET

from benches.django_api.runner import SERVICE

Order = apps.get_model(settings.ORDER_MODEL)


def kernel() -> Any:
    if wrapper := os.environ.get("PYXIOM_WRAPPER"):
        return runpy.run_path(wrapper)["settle_rows"]
    sys.path.insert(0, str(SERVICE))
    return runpy.run_path(str(SERVICE / "settlement.py"))["settle_rows"]


settle = kernel()


def completed(customer: int, limit: int) -> Any:
    # Each project stores currency units as a decimal with two fractional digits.
    return (
        Order.objects.filter(user_id=customer, status="COMPLETED")
        .annotate(cents=Cast(F(settings.TOTAL_FIELD) * 100, BigIntegerField()))
        .annotate(rate=Case(When(cents__gte=50000, then=Value(2)), default=Value(3)))
        .order_by("pk")
        .values_list("cents", "rate")[:limit]
    )


def statement(customer: int, rows: list[tuple[int, int]]) -> dict[str, int]:
    net, fee = settle(rows)
    return dict(customer=customer, orders=len(rows), net_cents=net, fee_cents=fee)


class Filters(forms.Form):
    limit = forms.IntegerField(min_value=1, max_value=4096)


@require_GET
def plain(request: HttpRequest, customer: int) -> JsonResponse:
    if not request.user.is_authenticated or request.user.pk != customer:
        return JsonResponse({"error": "forbidden"}, status=403)
    form = Filters(request.GET)
    if not form.is_valid():
        return JsonResponse(form.errors, status=400)
    rows = list(completed(customer, form.cleaned_data["limit"]))
    return JsonResponse(statement(customer, rows))


def drf_view(asynchronous: bool) -> Any:
    from rest_framework import serializers
    from rest_framework.exceptions import PermissionDenied
    from rest_framework.request import Request
    from rest_framework.response import Response

    class Params(serializers.Serializer):
        limit = serializers.IntegerField(min_value=1, max_value=4096)

    class Statement(serializers.Serializer):
        customer = serializers.IntegerField()
        orders = serializers.IntegerField()
        net_cents = serializers.IntegerField()
        fee_cents = serializers.IntegerField()

    def query(request: Request, customer: int) -> Any:
        if request.user.pk != customer:
            raise PermissionDenied
        params = Params(data=request.query_params)
        params.is_valid(raise_exception=True)
        return completed(customer, params.validated_data["limit"])

    if asynchronous:
        from adrf.views import APIView as AsyncAPIView  # type: ignore[import-untyped]

        class AsyncStatement(AsyncAPIView):
            async def get(self, request: Request, customer: int) -> Response:
                rows = [row async for row in query(request, customer)]
                return Response(Statement(statement(customer, rows)).data)

        return AsyncStatement.as_view()

    from rest_framework.views import APIView

    class SyncStatement(APIView):
        def get(self, request: Request, customer: int) -> Response:
            rows = list(query(request, customer))
            return Response(Statement(statement(customer, rows)).data)

    return SyncStatement.as_view()


stack = os.environ["PYXIOM_STACK"]
view = plain if stack == "django" else drf_view(stack == "async-drf")
urlpatterns = [path("customers/<int:customer>/statement", view)]
