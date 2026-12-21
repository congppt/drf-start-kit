"""Self-service profile use case: a user editing their own account."""

from dataclasses import dataclass

from apps.attachment.models import FileAsset
from apps.attachment.services import delete_assets, save_assets
from django.db import IntegrityError, transaction
from extensions.audit.context import require_actor
from utils.sentinel import UNSET, Unset

from ..models import User
from .common import apply_fields, integrity_conflict


@dataclass(frozen=True, slots=True)
class UpdateOwnProfileCommand:
    """The subset a user may change about themselves; no privileged field exists."""

    email: str | Unset = UNSET
    first_name: str | Unset = UNSET
    last_name: str | Unset = UNSET
    preferences: dict | Unset = UNSET


# Fields this use case may write. Deliberately disjoint from the administrative
# command: a privileged field has no path through here.
_PROFILE_FIELDS = ("email", "first_name", "last_name", "preferences")


def update_own_profile(
    user: User,
    command: UpdateOwnProfileCommand,
    *,
    avatar: FileAsset | None = None,
    is_public: bool = User.AVATAR_IS_PUBLIC,
) -> User:
    """Write profile fields and the avatar in a single row update.

    The avatar is a separate column, but not a separate write: it joins
    ``update_fields`` so one round trip covers both. ``save_assets`` validates
    ownership and marks the asset ``READY`` inside the same transaction, so a
    rejected file rolls the profile fields back with it.
    """
    actor = require_actor()
    previous = user.avatar
    changed = apply_fields(user, command, _PROFILE_FIELDS)

    replacing = avatar is not None and (previous is None or previous.pk != avatar.pk)
    if replacing:
        user.avatar = avatar
        changed.append("avatar")

    if not changed and avatar is None:
        return user

    try:
        with transaction.atomic():
            if changed:
                user.save(update_fields=changed)
            # Still validated on a same-asset resubmission, so a pending upload
            # cannot be silently accepted by skipping the check.
            if avatar is not None:
                save_assets(avatar, is_public=is_public, performed_by=actor)
            if replacing and previous is not None:
                delete_assets(FileAsset.objects.filter(pk=previous.pk))
    except IntegrityError as exc:
        raise integrity_conflict(exc) from exc
    return user
