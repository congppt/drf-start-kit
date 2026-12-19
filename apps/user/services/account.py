import logging

from apps.attachment.models import FileAsset
from apps.attachment.services import delete_assets, save_assets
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
    **fields,
) -> User:
    try:
        with transaction.atomic():
            user = User.objects.create_user(
                username=username,
                password=password,
                **fields,
            )
            user.groups.set(groups)
    except IntegrityError as exc:
        raise _handle_integrity_error(exc) from exc
    return user


def update_user(
    user: User,
    *,
    groups=None,
    **fields,
) -> User:
    for key, value in fields.items():
        setattr(user, key, value)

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
    **fields,
) -> User:
    actor = require_actor()
    previous = user.avatar
    with transaction.atomic():
        user = update_user(user, **fields)
        if avatar is None:
            return user
        user.avatar = avatar
        try:
            user.save()
        except IntegrityError as exc:
            raise _conflict_from_integrity_error(exc) from exc
        save_assets(avatar, is_public=is_public, performed_by=actor)
        if previous is not None and previous.pk != avatar.pk:
            delete_assets(FileAsset.objects.filter(pk=previous.pk))
    return user
