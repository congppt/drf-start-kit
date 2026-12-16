from django.apps import AppConfig
from django.conf import settings
from django.db import connection

from apps.shared_kernel.registries import PROBE_TIMEOUT_SECONDS, register_check


def _check_database() -> bool:
    try:
        connection.ensure_connection()
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return True
    finally:
        connection.close()


def _check_redis() -> bool | None:
    backend = settings.CACHES["default"]["BACKEND"]
    if "dummy" in backend.lower():
        return None

    import redis

    client = redis.Redis.from_url(
        settings.CACHES["default"]["LOCATION"],
        socket_connect_timeout=PROBE_TIMEOUT_SECONDS,
        socket_timeout=PROBE_TIMEOUT_SECONDS,
    )
    try:
        return bool(client.ping())
    finally:
        client.close()


class SharedKernelConfig(AppConfig):
    name = "apps.shared_kernel"

    def ready(self):
        register_check("database", _check_database)
        register_check("redis", _check_redis)
