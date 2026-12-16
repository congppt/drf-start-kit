import re
from collections.abc import Iterable

from django.contrib.auth.models import AbstractUser

from extensions.audit.context import require_actor

_USERNAME_MAX_LENGTH = 150
_APP_LABEL_RE = re.compile(r"[a-z][a-z0-9_]*\Z")
_ACTION_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
_SYSTEM_ACTOR_PREFIX = "system:"


class SystemActor:
    """
    Audit actor for a write with no persisted user.

    ``username`` is ``system:{app}:{action}``. Audit columns store that value for
    a system actor, and ``str(user.id)`` for a saved user. ``app`` is the Django
    app label. ``action`` is the kebab-case name of that app's command, task, or
    consumer.
    """

    def __init__(self, app: str, action: str):
        if not isinstance(app, str) or _APP_LABEL_RE.fullmatch(app) is None:
            raise ValueError("app must be a Django app label")
        if not isinstance(action, str) or _ACTION_RE.fullmatch(action) is None:
            raise ValueError("action must be kebab-case")
        username = f"{_SYSTEM_ACTOR_PREFIX}{app}:{action}"
        if len(username) > _USERNAME_MAX_LENGTH:
            raise ValueError(f"username must be at most {_USERNAME_MAX_LENGTH} characters")
        self.app = app
        self.action = action
        self.username = username


PerformedBy = SystemActor | AbstractUser


def extract_actor_identifier(actor: PerformedBy) -> str:
    identifier = str(getattr(actor, "id", actor.username))
    if not identifier:
        raise ValueError("Actor has no identifier")
    return identifier


def require_allowed_fields(fields: Iterable[str], allowed: tuple[str, ...]) -> tuple[str, ...]:
    selected = tuple(fields)
    unknown = sorted(set(selected) - set(allowed))
    if unknown:
        raise ValueError(f"unsupported actor fields: {unknown}; allowed: {list(allowed)}")
    return selected


def resolve_performed_by(value: PerformedBy | None = None) -> PerformedBy:
    """Explicit ``performed_by``, else the bound context actor; validate the result."""
    if value is None:
        value = require_actor()
    username = getattr(value, "username", None)
    if not isinstance(value, (SystemActor, AbstractUser)) or not isinstance(username, str) or not username:
        import sys

        caller = sys._getframe(1).f_code.co_name
        raise TypeError(
            f"{caller}() missing 1 required positional argument: "
            f"'performed_by' of type {SystemActor.__name__} or {AbstractUser.__name__}"
        )
    return value


def actor_name_expression(field: str):
    """
    Audit columns hold ``str(user.id)`` or ``system:{app}:{action}``.
    Map a system actor to a translated "System" label and a user id to that
    user's username. Missing users keep the raw id; NULL stays NULL.
    """
    from django.contrib.auth import get_user_model
    from django.utils.translation import gettext
    from extensions.models import BigIntegerField, CharField, expressions

    User = get_user_model()
    username = User._base_manager.filter(
        pk=expressions.Cast(expressions.OuterRef(field), BigIntegerField())
    ).values("username")[:1]
    return expressions.Case(
        expressions.When(**{f"{field}__startswith": _SYSTEM_ACTOR_PREFIX}, then=expressions.Value(gettext("System"))),
        expressions.When(
            **{f"{field}__regex": r"^[0-9]+$"},
            then=expressions.Coalesce(expressions.Subquery(username), expressions.F(field)),
        ),
        default=expressions.F(field),
        output_field=CharField(),
    )
