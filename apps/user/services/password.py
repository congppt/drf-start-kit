from apps.identity.services import blacklist_outstanding_refresh_tokens
from apps.user.exceptions import InvalidCurrentPassword
from apps.user.models import User
from django.db import transaction
from django.utils.translation import gettext_lazy as _


def change_password(
    user: User,
    *,
    new_password: str,
) -> User:
    with transaction.atomic():
        user.set_password(new_password)
        user.save()
        blacklist_outstanding_refresh_tokens(user)
    return user


def change_own_password(
    user: User,
    *,
    old_password: str,
    new_password: str,
) -> User:
    if not user.check_password(old_password):
        raise InvalidCurrentPassword(_("The current password is incorrect."))
    return change_password(user, new_password=new_password)
