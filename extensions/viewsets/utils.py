"""Read per-route attributes from a resolved DRF view (ViewSet/APIView/action; FBV as edge case)."""

from __future__ import annotations

from typing import Any

from extensions.constants import MISSING


def get_view_attr(view, name: str, default: Any = MISSING) -> Any:
    """
    Resolve an attribute wired onto a route the DRF way.

    Order: ``as_view``/``@action`` ``initkwargs`` → view class (``cls`` / ``view_class``)
    → attribute on the callable (FBV / ``whitelist``).
    """
    initkwargs = getattr(view, "initkwargs", None)
    if isinstance(initkwargs, dict) and name in initkwargs:
        return initkwargs[name]

    view_class = getattr(view, "cls", None) or getattr(view, "view_class", None)
    if view_class is not None and hasattr(view_class, name):
        return getattr(view_class, name)

    if hasattr(view, name):
        return getattr(view, name)
    return default
