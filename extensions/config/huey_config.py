"""Build Django ``HUEY`` settings from ``DB_URL``."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from extensions.config.utils.db_url import ParsedDatabaseUrl, parse_database_url


def build_huey_config(db_url: str, *, huey_workers: int) -> dict[str, Any]:
    """Build the ``HUEY`` settings dict for the URL engine."""
    if huey_workers < 1:
        raise EnvironmentError("huey_workers must be at least 1")

    parsed = parse_database_url(db_url)
    match parsed.scheme:
        case "postgresql":
            return _huey_from_url(
                parsed,
                huey_workers,
                huey_class="huey.PostgresHuey",
                connection_key="dsn",
            )
        case "sqlite":
            return _huey_core(parsed, huey_workers) | {
                "huey_class": "huey.SqliteHuey",
                "filename": _huey_sqlite_filename(parsed.name),
            }
        case "mysql":
            return _huey_from_url(
                parsed,
                huey_workers,
                huey_class="huey.contrib.sql_huey.SqlHuey",
                connection_key="database",
            )
        case unsupported:
            raise EnvironmentError(
                f"build_huey_config does not support DB_URL scheme {unsupported!r}; "
                "use postgresql, sqlite, or mysql"
            )


def _huey_from_url(
    parsed: ParsedDatabaseUrl,
    workers: int,
    *,
    huey_class: str,
    connection_key: str,
) -> dict[str, Any]:
    return _huey_core(parsed, workers) | {
        "huey_class": huey_class,
        "blocking": True,
        connection_key: parsed.url,
    }


def _huey_sqlite_filename(sqlite_path: str) -> str:
    if sqlite_path == ":memory:":
        return ":memory:"
    path = Path(sqlite_path)
    return str(path.with_name(f"{path.stem}-huey{path.suffix}"))


def _huey_consumer(*, workers: int) -> dict[str, Any]:
    return {
        "workers": workers,
        "worker_type": "thread",
        "initial_delay": 0.1,
        "backoff": 1.15,
        "max_delay": 10.0,
        "scheduler_interval": 1,
        "periodic": True,
        "check_worker_health": True,
        "health_check_interval": 1,
    }


def _huey_core(parsed: ParsedDatabaseUrl, workers: int) -> dict[str, Any]:
    return {
        "name": parsed.name if parsed.scheme != "sqlite" else "huey",
        "results": True,
        "store_none": False,
        "immediate": False,
        "utc": True,
        "consumer": _huey_consumer(workers=workers),
    }