"""Membership use cases: a user's place in a department."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..models import Department, Membership

if TYPE_CHECKING:
    from apps.user.models import User


def open_membership(user: User, department: Department) -> Membership:
    """Give ``user`` an open membership in ``department``; an open one is reused.

    The partial unique constraint allows one open row per pair, so this is the
    idempotent entry point for both account creation and the deploy bootstrap.

    The lookup names ``ended_at``, not ``is_active``: ``is_active`` is a
    generated column, so it may be filtered on but never written — passing it
    here would put it in the ``INSERT``. Closing a row is likewise an
    ``ended_at`` write; the database derives ``is_active`` from it.
    """
    membership, _created = Membership.objects.get_or_create(
        user=user,
        department=department,
        ended_at=None,
    )
    return membership
