from django.apps import AppConfig

from apps.shared_kernel.registries import register_choices


class DepartmentConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.department"

    def ready(self):
        from django.db.models.signals import post_migrate

        from apps.identity.auth_policy import register_authentication_rule

        from .models import DepartmentStatus
        from .policies import has_active_membership

        register_choices(DepartmentStatus)
        register_authentication_rule(has_active_membership)
        post_migrate.connect(_ensure_root_membership_on_migrate, sender=self)


def _ensure_root_membership_on_migrate(sender, using, **kwargs):
    """Bootstrap ``ROOT`` and, when root has no placement, put the root account in it.

    One of the sanctioned ``post_migrate`` receivers (see AGENTS.md). Both rows
    are ensured here rather than assumed: this receiver may run on a fresh
    database, and it is the only place that knows a root account needs a unit.
    """
    if using != "default":
        return

    from .services import ensure_root_membership

    ensure_root_membership()
