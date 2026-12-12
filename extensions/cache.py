from __future__ import annotations

import hashlib
import inspect
from collections.abc import Callable
from functools import wraps
from typing import Any, ParamSpec, TypeVar

import orjson
from django.core.cache import cache

from extensions.constants import MISSING

P = ParamSpec("P")
R = TypeVar("R")

__all__ = [
    "bump_memo_version",
    "cache",
    "clear_memo",
    "delete_memo",
    "hash_digest",
    "join_key",
    "make_memo_key",
    "memoize",
]


def join_key(*parts: str) -> str:
    """Join cache key segments with ``:`` (stable, readable namespaces)."""
    return ":".join(parts)


def hash_digest(value: str | bytes, *, n: int | None = None) -> str:
    """SHA-256 hex digest; optional ``n`` truncates for compact key parts."""
    data = value.encode("utf-8") if isinstance(value, str) else value
    digest = hashlib.sha256(data).hexdigest()
    return digest if n is None else digest[:n]


def _memo_version_key(key: str) -> str:
    # Keep a separate namespace for version keys to avoid collisions.
    return join_key("__ver__", key)


def _get_memo_version(base_key: str) -> int:
    version_key = _memo_version_key(base_key)
    v = cache.get(version_key)
    if isinstance(v, int) and v >= 1:
        return v
    # Initialize to 1 if missing/invalid.
    cache.set(version_key, 1, timeout=None)
    return 1


def bump_memo_version(key: str) -> int:
    """
    Increment the version for a memoize base key.

    This invalidates all keys generated via ``memoize(key=base_key, ...)`` (including
    arg/kwarg variants) without needing to enumerate and delete them.
    """

    version_key = _memo_version_key(key)

    # Some backends support atomic incr; others may raise.
    try:
        cache.add(version_key, 1, timeout=None)
        v = cache.incr(version_key)
        return int(v)
    except Exception:
        current = cache.get(version_key)
        try:
            current_int = int(current) if current is not None else 1
        except Exception:
            current_int = 1
        next_version = max(1, current_int) + 1
        cache.set(version_key, next_version, timeout=None)
        return next_version


def clear_memo(base_key: str) -> None:
    """
    Invalidate every ``memoize(key=base_key, ...)`` variant by bumping the version.
    Old values expire via their own TTL.
    """
    bump_memo_version(base_key)


def _canonical_arguments_payload(
    func: Callable[..., Any],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
) -> dict[str, Any]:
    """
    Map a concrete call's args/kwargs to a stable dict of parameter name -> value
    so that equivalent calls (e.g. f(1) vs f(x=1)) share the same memo key.

    If the call cannot be bound to the function's signature, fall back to the raw
    args/kwargs shape (legacy behavior).
    """

    try:
        sig = inspect.signature(func)
        bound = sig.bind(*args, **kwargs)
        bound.apply_defaults()
    except (TypeError, ValueError):
        return {"args": args, "kwargs": kwargs}

    return {name: bound.arguments[name] for name in sorted(bound.arguments)}


def _stable_arg_hash(
    func: Callable[..., Any],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
) -> str:
    canonical = _canonical_arguments_payload(func, args, kwargs)
    payload = orjson.dumps(canonical, option=orjson.OPT_SORT_KEYS, default=str)
    return hash_digest(payload)


def make_memo_key(
    *,
    key: str,
    func: Callable[..., Any],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    vary_on_args: bool = True,
) -> str:
    version = _get_memo_version(key)
    if not vary_on_args:
        return join_key(key, f"v{version}")
    return join_key(
        key,
        f"v{version}",
        f"{func.__module__}.{func.__qualname__}",
        _stable_arg_hash(func, args, kwargs),
    )


def delete_memo(
    *,
    base_key: str,
    func: Callable[..., Any],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    vary_on_args: bool = True,
) -> None:
    """
    Delete one specific memoized entry (when you know the exact call signature).

    Prefer ``clear_memo(base_key)`` to flush all variants.
    """
    key = make_memo_key(key=base_key, func=func, args=args, kwargs=kwargs, vary_on_args=vary_on_args)
    cache.delete(key)


def memoize(
    base_key: str,
    ttl: int | None,
    *,
    vary_on_args: bool = True,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """
    Memoize a function's return value in Django's default cache backend.

    Args:
        base_key: Base memo key namespace.
        ttl: Time-to-live in seconds. Pass None to cache forever.
        vary_on_args: If True, include a stable hash of the call in the key.
            Positional and keyword forms of the same arguments map to one key
            (via signature binding); otherwise falls back to hashing raw args/kwargs.
    """

    def decorator(fn: Callable[P, R]) -> Callable[P, R]:
        @wraps(fn)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            memo_key = make_memo_key(
                key=base_key,
                func=fn,
                args=args,  # type: ignore[arg-type]
                kwargs=kwargs,  # type: ignore[arg-type]
                vary_on_args=vary_on_args,
            )

            cached_value = cache.get(memo_key, default=MISSING)
            if cached_value is not MISSING:
                return cached_value  # type: ignore[return-value]

            result = fn(*args, **kwargs)
            cache.set(memo_key, result, timeout=ttl)
            return result

        return wrapper

    return decorator
