"""
Process-wide readiness check registry for `GET /api/health/ready/`.

Register from an app's `AppConfig.ready`:

    from apps.shared_kernel.registries import register_check

    register_check("storage", check_storage)

Removing the app from ``INSTALLED_APPS`` (so ``ready`` never runs) removes its checks.
A check takes no arguments and returns ``True`` when healthy, ``False`` when unhealthy,
or ``None`` when that service is not configured. ``None`` does not fail the probe.
"""

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from django.core.exceptions import ImproperlyConfigured

PROBE_TIMEOUT_SECONDS = 1

ReadinessCheck = Callable[[], bool | None]

_REGISTRY: dict[str, ReadinessCheck] = {}


def register_check(name: str, checker: ReadinessCheck) -> None:
    """Register a readiness check."""
    if name in _REGISTRY and checker is not _REGISTRY[name]:
        raise ImproperlyConfigured(f"Readiness check {name!r} duplicates an existing check")
    if not callable(checker):
        raise ImproperlyConfigured(f"Readiness check {name!r} must be callable")
    _REGISTRY[name] = checker


def run_checks() -> dict[str, bool | None]:
    checkers = _REGISTRY
    if not checkers:
        return {}
    pool = ThreadPoolExecutor(max_workers=len(checkers))
    futures = {name: pool.submit(checker) for name, checker in checkers.items()}
    deadline = time.monotonic() + PROBE_TIMEOUT_SECONDS
    checks: dict[str, bool | None] = {}
    try:
        for name, future in futures.items():
            remaining = deadline - time.monotonic()
            if future.done():
                try:
                    checks[name] = future.result()
                except Exception:
                    checks[name] = False
            elif remaining <= 0:
                checks[name] = False
            else:
                try:
                    checks[name] = future.result(timeout=remaining)
                except Exception:
                    checks[name] = False
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return checks
