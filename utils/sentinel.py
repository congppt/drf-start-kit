"""Sentinels for values that must be distinguished from ``None``."""

from typing import Final


class Unset:
    """Marks an omitted argument, so an explicit ``None`` still means "clear it"."""

    __slots__ = ()

    def __repr__(self) -> str:
        return "UNSET"


UNSET: Final = Unset()
