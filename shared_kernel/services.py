from collections.abc import Iterable

from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.db.models import BigIntegerField, Case, CharField, Choices, F, OuterRef, QuerySet, Subquery, Value, When
from django.db.models.functions import Cast, Coalesce
from django.utils.translation import gettext

AUDIT_ACTOR_FIELDS = ("created_by", "updated_by", "deleted_by")


def _actor_name(field: str):
    """
    Audit columns hold ``str(user.id)`` or ``system:{app}:{action}``.
    Map a system actor to ``_("System")`` and a user id to that user's username.
    A user id with no matching row keeps its raw value; NULL stays NULL.
    """
    User = get_user_model()
    username = User._base_manager.filter(pk=Cast(OuterRef(field), BigIntegerField())).values("username")[:1]
    return Case(
        When(**{f"{field}__startswith": "system:"}, then=Value(gettext("System"))),
        # Guard the bigint cast so only numeric ids reach the subquery.
        When(**{f"{field}__regex": r"^[0-9]+$"}, then=Coalesce(Subquery(username), F(field))),
        default=F(field),
        output_field=CharField(),
    )


def annotate_audit_actors(
    queryset: QuerySet, fields: Iterable[str] = AUDIT_ACTOR_FIELDS, suffix: str = "_name"
) -> QuerySet:
    """
    Annotate each audit actor field with a readable name, e.g. ``created_by``
    becomes ``created_by_name``: the username for a user, ``_("System")`` for
    a system actor. The label is translated in the language active at call time.
    """
    return queryset.annotate(**{f"{field}{suffix}": _actor_name(field) for field in fields})


# Enum options served in one payload by `GET /api/choices/`.
_registry: dict[str, type[Choices]] = {}


def register_choices(*enums: type[Choices]) -> None:
    """
    Register enums for `GET /api/choices/`, from an app's `AppConfig.ready`.

    The key is the enum name in camelCase (`DepartmentType` → `departmentType`,
    the FE `ChoiceKey`). Only whole enums belong here: a subset a form may pick
    is a business rule and gets its own endpoint (e.g. `departments/type-options/`).
    """
    for enum in enums:
        key = enum.__name__[0].lower() + enum.__name__[1:]
        if key in _registry:
            raise ImproperlyConfigured(f"Choice key `{key}` is registered twice.")
        _registry[key] = enum


def registered_choices() -> dict[str, list[Choices]]:
    return {key: list(enum) for key, enum in _registry.items()}