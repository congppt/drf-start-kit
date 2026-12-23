"""Department bootstrap: the ``ROOT`` organization unit and the root account's place in it."""

import env
from apps.user.models import User
from apps.user.services import ensure_root_user

from ..models import Department, Membership
from .membership import open_membership

ROOT_CODE = "ROOT"


def ensure_root_department() -> Department:
    """Create ``ROOT`` on first migrate; an existing row is left untouched."""
    department, _created = Department.objects.get_or_create(
        pk=ROOT_CODE,
        defaults={"name": ROOT_CODE},
    )
    return department


def ensure_root_membership() -> Membership | None:
    """Place the root account in ``ROOT`` only when it has no placement at all.

    Bootstrap must not undo an operator's decision: if root already holds an
    open membership — possibly in another unit — adding ``ROOT`` would give the
    account a second placement on every ``migrate``. ``OVERRIDE_ROOT`` is the
    explicit "reset root" switch, so it does force the ``ROOT`` row.

    Returns the membership it opened, or ``None`` when root already had an open
    one and no override was requested.
    """
    department = ensure_root_department()
    user: User = ensure_root_user()

    if not env.OVERRIDE_ROOT and Membership.objects.filter(user=user, is_active=True).exists():
        return None
    return open_membership(user, department)
