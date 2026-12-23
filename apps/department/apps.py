from django.apps import AppConfig

from apps.shared_kernel.registries import register_choices


class DepartmentConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.department"

    def ready(self):
        from django.db.models.signals import post_migrate

        from apps.identity.auth_policy import register_authentication_rule

        # from .authentication import has_active_primary_department
        from .models import DepartmentStatus

        register_choices(DepartmentStatus)
        # register_authentication_rule(has_active_primary_department)
        post_migrate.connect(_ensure_root_department_on_migrate, sender=self)


def _ensure_root_department_on_migrate(sender, using, **kwargs):
    """Bootstrap ``ROOT`` and place the root account inside it.

    One of the sanctioned ``post_migrate`` receivers (see AGENTS.md). The unit
    is this app's; the account is the user app's, ensured here through
    :func:`ensure_root_user` so this receiver works whether or not the user
    receiver already ran.
    """
    if using != "default":
        return

    from .services import ensure_root_department

    ensure_root_department()
