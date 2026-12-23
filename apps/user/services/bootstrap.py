import env
from apps.identity.defaults import ADMIN_GROUP_NAME, default_group_pk
from apps.identity.services import ensure_default_groups
from apps.user.models import User
from extensions.audit import SystemActor

_SYS_ENSURE_ROOT_USER = SystemActor("user", "ensure-root-user")


def ensure_root_user() -> User:
    """Create or repair the deploy's root account."""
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
        updated_fields = set()
        if user.is_deleted:
            user.restore()
        if not user.is_active:
            user.is_active = True
            updated_fields.add("is_active")
        if env.OVERRIDE_ROOT:
            user.set_password(password)
            updated_fields.add("password")
        if updated_fields:
            # Only save if there's actual changes.
            user.save(update_fields=updated_fields, performed_by=_SYS_ENSURE_ROOT_USER)

    admin_group = default_group_pk(ADMIN_GROUP_NAME)
    if not user.groups.filter(pk=admin_group).exists():
        user.groups.add(admin_group)
    return user
