from __future__ import annotations

from datetime import datetime
from typing import Iterable

from django.utils.dateparse import parse_datetime as django_parse_datetime


def parse_int(value: object, default: int | None = None) -> int | None:
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    cleaned = str(value).strip()
    if not cleaned:
        return default
    try:
        return int(cleaned)
    except ValueError:
        return default


def parse_bool(value: object, default: bool | None = None) -> bool | None:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    cleaned = str(value).strip().lower()
    if cleaned in {"1", "true", "yes", "on"}:
        return True
    if cleaned in {"0", "false", "no", "off"}:
        return False
    return default


def parse_datetime(value: object, default: datetime | None = None) -> datetime | None:
    if value is None:
        return default
    if isinstance(value, datetime):
        return value
    cleaned = str(value).strip()
    if not cleaned:
        return default
    parsed = django_parse_datetime(cleaned)
    return parsed if parsed is not None else default


def parse_str_list(values: Iterable[object]) -> list[str]:
    result: list[str] = []
    for raw in values:
        for part in str(raw).split(","):
            cleaned = part.strip()
            if cleaned:
                result.append(cleaned)
    return result


def parse_int_list(values: Iterable[object]) -> list[int]:
    result: list[int] = []
    for item in parse_str_list(values):
        parsed = parse_int(item)
        if parsed is not None:
            result.append(parsed)
    return result
