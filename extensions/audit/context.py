"""
Per-task audit actor for the current call (``contextvars.ContextVar``).

HTTP requests are bound by ``AuditActorMiddleware`` from ``request.user``
(set earlier by ``JWTAuthenticationMiddleware``). ``AuditableModel`` writes
use ``performed_by=`` when given, otherwise ``require_actor()`` from this
context. Workers and management commands ``bind_actor`` at entry (or pass
``performed_by`` explicitly).

``_actor`` is a ``ContextVar``, not a plain global: each asyncio Task / context
copy has its own value, so concurrent ASGI requests do not share an actor.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from extensions.audit.models import PerformedBy

_actor: ContextVar[PerformedBy | None] = ContextVar("audit_actor", default=None)


def require_actor() -> PerformedBy:
    actor = _actor.get()
    if actor is None:
        raise RuntimeError(
            "audit actor is not bound; pass performed_by=... or call "
            "bind_actor(...) (HTTP: AuditActorMiddleware)"
        )
    return actor


@contextmanager
def bind_actor(actor: PerformedBy) -> Iterator[PerformedBy]:
    token = _actor.set(actor)
    try:
        yield actor
    finally:
        _actor.reset(token)
