"""Authentication policy shared by login, token refresh, and request auth."""

from __future__ import annotations

from .models import User


def user_can_authenticate(user: User | None) -> bool:
    """An active account inside an active department may authenticate.

    Deactivating a department blocks login, token refresh, and already-issued
    access tokens (``extensions.auth.JWTAuthentication`` applies this rule too).
    """
    return user is not None and user.is_active and user.department.is_active
