"""Build Django ``DATABASES['default']`` from ``DB_URL``."""

from __future__ import annotations

from typing import Any

from extensions.config.utils.db_url import ParsedDatabaseUrl, parse_database_url


def build_database_config(
    db_url: str,
    *,
    db_pool_min_size: int,
    db_pool_max_size: int,
) -> dict[str, Any]:
    """Build ``DATABASES['default']`` for the URL engine."""
    parsed = parse_database_url(db_url)
    match parsed.scheme:
        case "postgresql":
            return _relational_django_database(
                parsed,
                engine="django.db.backends.postgresql",
                options={
                    "pool": {"min_size": db_pool_min_size, "max_size": db_pool_max_size},
                    **parsed.options,
                },
            )
        case "sqlite":
            return _sqlite_django_database(parsed)
        case "mysql":
            return _relational_django_database(
                parsed,
                engine="django.db.backends.mysql",
                options=_mysql_django_options(parsed),
            )
        case unsupported:
            raise EnvironmentError(
                f"build_database_config does not support DB_URL scheme {unsupported!r}; "
                "use postgresql, sqlite, or mysql"
            )


def _relational_django_database(
    parsed: ParsedDatabaseUrl,
    *,
    engine: str,
    options: dict[str, Any],
) -> dict[str, Any]:
    database: dict[str, Any] = {
        "ENGINE": engine,
        "NAME": parsed.name,
        "USER": parsed.user,
        "PASSWORD": parsed.password,
        # Explicit: use transaction.atomic in use cases — never request-scoped.
        "ATOMIC_REQUESTS": False,
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": options,
    }
    if parsed.host:
        database["HOST"] = parsed.host
    if parsed.port is not None:
        database["PORT"] = parsed.port
    return database


def _mysql_django_options(parsed: ParsedDatabaseUrl) -> dict[str, Any]:
    options = dict(parsed.options)
    options.setdefault("init_command", "SET sql_mode='STRICT_TRANS_TABLES'")
    return options


def _sqlite_django_database(parsed: ParsedDatabaseUrl) -> dict[str, Any]:
    database: dict[str, Any] = {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": parsed.name,
        "ATOMIC_REQUESTS": False,
    }
    if parsed.options:
        database["OPTIONS"] = parsed.options
    return database