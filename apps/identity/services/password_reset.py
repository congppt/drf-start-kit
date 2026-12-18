from django.contrib.auth.tokens import default_token_generator
from django.db import transaction
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from django.utils.translation import gettext_lazy as _

from apps.identity.exceptions import InvalidPasswordResetToken
from apps.identity.tasks import email as email_tasks
from apps.user.models import User
from extensions.audit import SystemActor

from .token import blacklist_outstanding_refresh_tokens

_SYS_RESET_PASSWORD = SystemActor("identity", "reset-password")


def request_password_reset(email: str) -> None:
    user = User.objects.filter(
        email__iexact=email,
        is_active=True,
    ).first()
    if user is not None:
        email_tasks.send_password_reset_email(user.pk)


def confirm_password_reset(uid: str, token: str, new_password: str) -> User:
    try:
        user_id = force_str(urlsafe_base64_decode(uid))
        user = User.objects.get(pk=user_id, is_active=True)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist) as exc:
        raise InvalidPasswordResetToken(
            _("The password reset link is invalid or has expired.")
        ) from exc

    if not default_token_generator.check_token(user, token):
        raise InvalidPasswordResetToken(
            _("The password reset link is invalid or has expired.")
        )

    with transaction.atomic():
        user.set_password(new_password)
        user.save(performed_by=_SYS_RESET_PASSWORD)
        blacklist_outstanding_refresh_tokens(user)
    return user
