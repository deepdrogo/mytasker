from __future__ import annotations

from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from apps.countdowns import services
from apps.countdowns.serializers import (
    BrokenSerializer,
    CountdownCreateSerializer,
    CountdownInputSerializer,
    CountdownSerializer,
)


def _serialize(user, countdowns, *, many: bool):
    items = list(countdowns) if many else [countdowns]
    summaries = {c.pk: summary for c, summary in services.with_summaries(user, items)}
    return CountdownSerializer(countdowns, many=many, context={"summaries": summaries}).data


@api_view(["GET", "POST"])
def countdowns(request):
    user = request.user
    if request.method == "POST":
        serializer = CountdownCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        countdown = services.create_countdown(user, **serializer.validated_data)
        return Response(_serialize(user, countdown, many=False), status=status.HTTP_201_CREATED)
    dashboard_only = request.query_params.get("dashboard") in ("1", "true")
    return Response(_serialize(user, services.list_countdowns(user, dashboard_only=dashboard_only), many=True))


@api_view(["GET", "PATCH", "DELETE"])
def countdown_detail(request, pk: int):
    user = request.user
    if request.method == "DELETE":
        services.delete_countdown(user, int(pk))
        return Response(status=status.HTTP_204_NO_CONTENT)
    if request.method == "PATCH":
        serializer = CountdownInputSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        countdown = services.update_countdown(user, int(pk), **serializer.validated_data)
    else:
        countdown = services.get_countdown(user, int(pk))
    return Response(_serialize(user, countdown, many=False))


@api_view(["POST"])
def countdown_broken(request, pk: int):
    """Mark a day broken (true) or clear it (false). `date` defaults to today."""
    serializer = BrokenSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    countdown = services.set_broken(request.user, int(pk), broken=data["broken"], day=data.get("date"))
    return Response(_serialize(request.user, countdown, many=False))
