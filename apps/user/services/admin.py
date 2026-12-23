"""Administrative user account use cases: create and full update."""

from collections.abc import Mapping, Sequence
from typing import Any

from apps.identity.models import Group
from django.db import IntegrityError, transaction

from ..models import User
from .common import apply_fields, integrity_conflict

# Columns ``update_user`` may write, in model order. ``groups`` is a M2M and
# travels as its own argument; the tuple also builds ``update_fields``.
_EDITABLE_FIELDS = (
    "email",
    "first_name",
    "last_name",
    "preferences",
    "is_active",
    "is_staff",
    "is_superuser",
)


def create_user(validated_data: Mapping[str, Any], *, groups: Sequence[Group]) -> User:
    try:
        with transaction.atomic():
            user = User.objects.create_user(**validated_data)
            user.groups.set(groups)
    except IntegrityError as exc:
        raise integrity_conflict(exc) from exc
    return user


def update_user(
    user: User,
    validated_data: Mapping[str, Any],
    *,
    groups: Sequence[Group] | None = None,
) -> User:
    changed = apply_fields(user, validated_data, _EDITABLE_FIELDS)

    # A request that sets nothing must not write: an unconditional ``save()``
    # would bump ``updated_at`` and rewrite every column, so two concurrent
    # PATCHes of different fields would overwrite each other.
    if not changed and groups is None:
        return user

    try:
        with transaction.atomic():
            if changed:
                user.save(update_fields=changed)
            if groups is not None:
                user.groups.set(groups)
    except IntegrityError as exc:
        raise integrity_conflict(exc) from exc
    return user
