"""Parse ``DB_URL`` (internal)."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import parse_qs, unquote, urlparse


@dataclass(frozen=True, slots=True)
class ParsedDatabaseUrl:
    scheme: str
    url: str
    name: str
    host: str | None
    port: int | None
    user: str | None
    password: str | None
    options: dict[str, str]


def parse_database_url(db_url: str) -> ParsedDatabaseUrl:
    parsed = urlparse(db_url)
    scheme = _normalize_scheme(parsed.scheme)
    query = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
    name = _database_name(parsed, scheme)
    return ParsedDatabaseUrl(
        scheme=scheme,
        url=db_url,
        name=name,
        host=parsed.hostname,
        port=parsed.port,
        user=_url_userinfo(parsed.username),
        password=_url_userinfo(parsed.password),
        options=query,
    )


def _url_userinfo(value: str | None) -> str | None:
    if value is None:
        return None
    return unquote(value)


def _normalize_scheme(scheme: str) -> str:
    value = (scheme or "").lower()
    if value in {"postgres", "postgresql"}:
        return "postgresql"
    if value in {"sqlite", "sqlite3"}:
        return "sqlite"
    if value in {"mysql", "mariadb"}:
        return "mysql"
    return value


def _database_name(parsed, scheme: str) -> str:
    if scheme == "sqlite":
        return _sqlite_path(parsed)
    path = (parsed.path or "").lstrip("/")
    if not path:
        raise EnvironmentError("DB_URL is missing a database name")
    return unquote(path)


def _sqlite_path(parsed) -> str:
    if parsed.netloc == ":memory:" or parsed.path in {":memory:", "/:memory:"}:
        return ":memory:"
    raw = unquote(parsed.path or "")
    if not raw or raw == "/":
        raise EnvironmentError("SQLite DB_URL must include a database file path")
    while raw.startswith("//") and not (len(raw) >= 4 and raw[2] == ":"):
        raw = raw[1:]
    if len(raw) >= 3 and raw[0] == "/" and raw[2] == ":":
        return raw[1:]
    return raw