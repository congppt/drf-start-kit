import env
from apps.identity.defaults import ADMIN_GROUP_NAME, default_group_pk
from apps.identity.services import ensure_default_groups
from extensions.audit import SystemActor

from .models import User

_SYS_ENSURE_ROOT_USER = SystemActor("user", "ensure-root-user")


def ensure_root_user() -> User:
    ensure_default_groups()

    username = env.ROOT_USERNAME
    password = env.ROOT_PASSWORD
    user = User.all_objects.filter(username=username).first()
    if user is None:
        user = User.objects.create_superuser(
            username=username,
            password=password,
            performed_by=_SYS_ENSURE_ROOT_USER,
        )
    else:
        if user.is_deleted:
            user.restore()
        if env.OVERRIDE_ROOT:
            user.set_password(password)
        user.is_superuser = True
        user.is_staff = True
        user.is_active = True
        user.save(performed_by=_SYS_ENSURE_ROOT_USER)

    user.groups.add(default_group_pk(ADMIN_GROUP_NAME))
    return user