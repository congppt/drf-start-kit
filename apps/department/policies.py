"""Department half of the login gate: a member needs an active unit."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .models import DepartmentStatus, Membership

if TYPE_CHECKING:
    from apps.user.models import User


def has_active_membership(user: User) -> bool:
    """Whether ``user`` holds an open membership in an active department.

    Filters on the generated ``is_active`` column rather than
    ``ended_at IS NULL``: the column exists to be indexed, and a ``NULL``
    predicate cannot use that index. Writes still go through ``ended_at``.

    Deactivating a department therefore blocks login, token refresh, and
    already-issued access tokens: ``extensions.auth.JWTAuthentication`` applies
    the registered rules on every request, not only at login.
    """
    return Membership.objects.filter(
        user=user,
        is_active=True,
        department__status=DepartmentStatus.ACTIVE,
    ).exists()
