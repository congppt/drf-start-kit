import logging

from apps.attachment.models import FileAsset
from apps.attachment.services import delete_assets, save_assets
from apps.department.models import Department
from apps.user.models import User
from django.db import IntegrityError, transaction
from django.utils.translation import gettext_lazy as _
from extensions.audit.context import require_actor
from extensions.exceptions.application import Conflict

logger = logging.getLogger(__name__)


def _handle_integrity_error(exc: IntegrityError) -> Conflict:
    diag = getattr(exc.__cause__, "diag", None)
    constraint_name = getattr(diag, "constraint_name", None)
    logger.warning(
        "Database integrity conflict in user service",
        extra={"constraint_name": constraint_name},
    )
    return Conflict(_("A database conflict occurred."))


def create_user(
    *,
    username: str,
    password: str,
    groups,
    department: Department,
    email: str = "",
    first_name: str = "",
    last_name: str = "",
    preferences: dict | None = None,
    is_active: bool = True,
    is_staff: bool = False,
    is_superuser: bool = False,
) -> User:
    try:
        with transaction.atomic():
            user = User.objects.create_user(
                username=username,
                password=password,
                email=email,
                first_name=first_name,
                last_name=last_name,
                department=department,
                preferences=preferences if preferences is not None else {},
                is_active=is_active,
                is_staff=is_staff,
                is_superuser=is_superuser,
            )
            user.groups.set(groups)
    except IntegrityError as exc:
        raise _handle_integrity_error(exc) from exc
    return user


def update_user(
    user: User,
    *,
    groups=None,
    email: str | None = None,
    first_name: str | None = None,
    last_name: str | None = None,
    department: Department | None = None,
    preferences: dict | None = None,
    is_active: bool | None = None,
    is_staff: bool | None = None,
    is_superuser: bool | None = None,
) -> User:
    if email is not None:
        user.email = email
    if first_name is not None:
        user.first_name = first_name
    if last_name is not None:
        user.last_name = last_name
    if department is not None:
        user.department = department
    if preferences is not None:
        user.preferences = preferences
    if is_active is not None:
        user.is_active = is_active
    if is_staff is not None:
        user.is_staff = is_staff
    if is_superuser is not None:
        user.is_superuser = is_superuser

    try:
        with transaction.atomic():
            user.save()
            if groups is not None:
                user.groups.set(groups)
    except IntegrityError as exc:
        raise _handle_integrity_error(exc) from exc
    return user


def update_user_self(
    user: User,
    *,
    avatar: FileAsset | None = None,
    is_public: bool = User.AVATAR_IS_PUBLIC,
    email: str | None = None,
    first_name: str | None = None,
    last_name: str | None = None,
    preferences: dict | None = None,
) -> User:
    actor = require_actor()
    previous = user.avatar
    with transaction.atomic():
        user = update_user(
            user,
            email=email,
            first_name=first_name,
            last_name=last_name,
            preferences=preferences,
        )
        if avatar is None:
            return user
        user.avatar = avatar
        try:
            user.save()
        except IntegrityError as exc:
            raise _handle_integrity_error(exc) from exc
        save_assets(avatar, is_public=is_public, performed_by=actor)
        if previous is not None and previous.pk != avatar.pk:
            delete_assets(FileAsset.objects.filter(pk=previous.pk))
    return user
