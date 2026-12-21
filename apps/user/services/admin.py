"""Administrative user account use cases: create and full update."""

from collections.abc import Sequence
from dataclasses import dataclass, field

from apps.department.models import Department
from apps.identity.models import Group
from django.db import IntegrityError, transaction
from utils.sentinel import UNSET, Unset

from ..models import User
from .common import apply_fields, integrity_conflict


@dataclass(frozen=True, slots=True)
class CreateUserCommand:
    """Everything a new account needs; every field is an initial value."""

    username: str
    password: str
    groups: Sequence[Group]
    department: Department
    email: str = ""
    first_name: str = ""
    last_name: str = ""
    preferences: dict = field(default_factory=dict)
    is_active: bool = True
    is_staff: bool = False
    is_superuser: bool = False


@dataclass(frozen=True, slots=True)
class UpdateUserCommand:
    """Editable fields of a user account, as an administrative update sees them.

    ``UNSET`` means "leave unchanged", so an omitted field is never written.
    New fields default to ``UNSET``, so adding one never breaks an existing
    call site.
    """

    groups: Sequence[Group] | Unset = UNSET
    email: str | Unset = UNSET
    first_name: str | Unset = UNSET
    last_name: str | Unset = UNSET
    department: Department | Unset = UNSET
    preferences: dict | Unset = UNSET
    is_active: bool | Unset = UNSET
    is_staff: bool | Unset = UNSET
    is_superuser: bool | Unset = UNSET


# Columns ``UpdateUserCommand`` may write, in model order. Explicit rather than
# ``dataclasses.fields()`` because ``groups`` is a M2M written separately, and
# because this tuple also builds ``update_fields``.
_EDITABLE_FIELDS = (
    "email",
    "first_name",
    "last_name",
    "department",
    "preferences",
    "is_active",
    "is_staff",
    "is_superuser",
)


def create_user(command: CreateUserCommand) -> User:
    try:
        with transaction.atomic():
            user = User.objects.create_user(
                username=command.username,
                password=command.password,
                email=command.email,
                first_name=command.first_name,
                last_name=command.last_name,
                department=command.department,
                preferences=command.preferences,
                is_active=command.is_active,
                is_staff=command.is_staff,
                is_superuser=command.is_superuser,
            )
            user.groups.set(command.groups)
    except IntegrityError as exc:
        raise integrity_conflict(exc) from exc
    return user


def update_user(user: User, command: UpdateUserCommand) -> User:
    changed = apply_fields(user, command, _EDITABLE_FIELDS)

    # A command that sets nothing must not write: an unconditional ``save()``
    # would bump ``updated_at`` and rewrite every column, so two concurrent
    # PATCHes of different fields would overwrite each other.
    if not changed and command.groups is UNSET:
        return user

    try:
        with transaction.atomic():
            if changed:
                user.save(update_fields=changed)
            if command.groups is not UNSET:
                user.groups.set(command.groups)
    except IntegrityError as exc:
        raise integrity_conflict(exc) from exc
    return user
