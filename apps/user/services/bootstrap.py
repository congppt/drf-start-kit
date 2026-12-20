import env
from apps.department.services import ensure_root_department
from apps.identity.defaults import ADMIN_GROUP_NAME, default_group_pk
from apps.identity.services import ensure_default_groups
from apps.user.models import User
from extensions.audit import SystemActor

_SYS_ENSURE_ROOT_USER = SystemActor("user", "ensure-root-user")


def ensure_root_user() -> User:
    ensure_default_groups()
    # Idempotent: also covers the case where this app's post_migrate runs first.
    root_department = ensure_root_department()

    username = env.ROOT_USERNAME
    password = env.ROOT_PASSWORD
    user = User.all_objects.filter(username=username).first()
    if user is None:
        user = User.objects.create_superuser(
            username=username,
            password=password,
            department=root_department,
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
        # The root account always belongs to the root organization unit.
        user.department = root_department
        user.save(performed_by=_SYS_ENSURE_ROOT_USER)

    user.groups.add(default_group_pk(ADMIN_GROUP_NAME))
    return user
