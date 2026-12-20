from uuid import uuid4

from django.apps import AppConfig
from django.db import connection

from apps.shared_kernel.registries import register_check


def _check_database() -> bool:
    try:
        connection.ensure_connection()
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return True
    finally:
        connection.close()


def _check_cache() -> bool | None:
    from django.core.cache import cache

    # Compatible with any backends.
    key = f".health/{uuid4().hex}"
    try:
        cache.set(key, "1", timeout=5)
        cache.delete(key)
    except Exception:
        return False
    return True


class SharedKernelConfig(AppConfig):
    name = "apps.shared_kernel"

    def ready(self):
        register_check("database", _check_database)
        register_check("cache", _check_cache)
        from extensions.config import telemetry

        telemetry.config()
