import logging

from django.core.cache import cache
from django.db import DatabaseError, connection
from drf_spectacular.utils import extend_schema, inline_serializer
from redis.exceptions import RedisError
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

logger = logging.getLogger(__name__)


class OpenView(APIView):
    """For checks made by machines: no sign-in and no rate limit."""

    authentication_classes: list[type] = []
    permission_classes = [AllowAny]
    throttle_classes: list[type] = []


class LiveView(OpenView):
    """Is the process running? If this fails, restart it."""

    @extend_schema(responses=inline_serializer("Live", {"status": serializers.CharField()}))
    def get(self, request: Request) -> Response:
        return Response({"status": "ok"})


class ReadyView(OpenView):
    """Can this process handle requests? If this fails, stop sending it traffic.

    Only the database decides that. Without Redis, check-outs still work.
    """

    @extend_schema(
        responses=inline_serializer(
            "Ready",
            {
                "status": serializers.CharField(),
                "database": serializers.CharField(),
                "redis": serializers.CharField(),
            },
        )
    )
    def get(self, request: Request) -> Response:
        database = self.check_database()
        body = {
            "status": "ok" if database else "unavailable",
            "database": "ok" if database else "down",
            "redis": "ok" if self.check_redis() else "down",
        }
        return Response(body, status=200 if database else 503)

    def check_database(self) -> bool:
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
            return True
        except DatabaseError:
            # The details go to the log only. They can include host names.
            logger.exception("database check failed")
            return False

    def check_redis(self) -> bool:
        try:
            cache.get("health")
            return True
        except RedisError:
            logger.warning("redis check failed")
            return False
