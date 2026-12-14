from __future__ import annotations

from typing import Any
from uuid import UUID


def none_if_blank(value: Any) -> Any:
    """Map empty string → ``None`` so callers only test ``is None``."""
    return None if value == "" else value


def normalize_bulk_key(value: Any) -> str:
    if isinstance(value, UUID):
        return str(value)
    return str(value)
