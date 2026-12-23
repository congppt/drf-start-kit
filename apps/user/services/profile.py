"""Self-service profile use case: a user editing their own account."""

from collections.abc import Mapping
from typing import Any

from apps.attachment.models import FileAsset
from apps.attachment.services import delete_assets, save_assets
from django.db import IntegrityError, transaction
from extensions.audit.context import require_actor

from ..models import User
from .common import apply_fields, integrity_conflict

# Fields this use case may write. Deliberately disjoint from the administrative
# set: a privileged field has no path through here. ``avatar`` is absent on
# purpose — it needs side effects, so it gets its own branch below.
_PROFILE_FIELDS = ("email", "first_name", "last_name", "preferences")


def update_own_profile(user: User, validated_data: Mapping[str, Any]) -> User:
    """Write the submitted profile fields and the avatar in a single row update.

    Flat fields, so ``validated_data`` is the input — the serializer already
    pinned what a user may send. ``avatar`` is a nullable column, so it carries
    three states and the mapping key distinguishes them without a sentinel: an
    absent key keeps the current file, an explicit ``None`` clears it, an asset
    replaces it. Key presence *is* the "submitted" marker.

    Avatar visibility is ``User.AVATAR_IS_PUBLIC``, read here rather than passed
    in: it is this app's rule about its own field, not a presentation choice. The
    serializer's ``is_public`` describes the upload it requests, not the avatar a
    record may link.

    The avatar is a separate column but not a separate write: it joins
    ``update_fields`` so one round trip covers both. ``save_assets`` validates
    ownership and marks the asset ``READY`` inside the same transaction, so a
    rejected file rolls the profile fields back with it.
    """
    actor = require_actor()
    previous = user.avatar
    submitted = "avatar" in validated_data
    avatar: FileAsset | None = validated_data.get("avatar")
    changed = apply_fields(user, validated_data, _PROFILE_FIELDS)

    if submitted and avatar is None:
        # Explicit ``null``: clear the column; the old asset is deleted below.
        if previous is not None:
            user.avatar = None
            changed.append("avatar")
    elif submitted and (previous is None or previous.pk != avatar.pk):
        user.avatar = avatar
        changed.append("avatar")

    # Clearing an avatar that was never set is a no-op, as is a request that
    # sets nothing: neither may bump ``updated_at``.
    discarding = submitted and previous is not None and (avatar is None or previous.pk != avatar.pk)
    if not changed and not discarding:
        return user

    try:
        with transaction.atomic():
            if changed:
                user.save(update_fields=changed)
            # Still validated on a same-asset resubmission, so a pending upload
            # cannot be silently accepted by skipping the check.
            if avatar is not None:
                save_assets(avatar, is_public=User.AVATAR_IS_PUBLIC, performed_by=actor)
            if discarding:
                delete_assets(FileAsset.objects.filter(pk=previous.pk))
    except IntegrityError as exc:
        raise integrity_conflict(exc) from exc
    return user
