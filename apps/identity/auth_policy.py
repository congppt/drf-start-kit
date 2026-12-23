"""
Identity owns the gate — login, refresh, and every request through
``extensions.auth.JWTAuthentication`` ask one question. It does not own the
facts the answer depends on, so the apps that do register their own rule from
``AppConfig.ready``:

    register_authentication_rule(default_user_authentication_rule)  # apps.user
    register_authentication_rule(has_active_membership)             # apps.department

Set ``SIMPLE_JWT["USER_AUTHENTICATION_RULE"]`` to :func:`user_can_authenticate`.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from django.core.exceptions import ImproperlyConfigured

if TYPE_CHECKING:
    from apps.user.models import User

AuthenticationRule = Callable[["User | None"], bool]

_RULES: list[AuthenticationRule] = []


def register_authentication_rule(rule: AuthenticationRule) -> None:
    """Add ``rule`` to the gate. Called from the owning app's ``AppConfig.ready``."""
    if not callable(rule):
        raise ImproperlyConfigured(f"Authentication rule {rule!r} must be callable.")
    if any(registered is rule for registered in _RULES):
        return
    _RULES.append(rule)


def user_can_authenticate(user: User | None) -> bool:
    """Whether ``user`` may hold a session: every registered rule accepts it."""
    if user is None or not _RULES:
        return False
    return all(rule(user) for rule in _RULES)


__all__ = [
    "AuthenticationRule",
    "register_authentication_rule",
    "user_can_authenticate",
]
