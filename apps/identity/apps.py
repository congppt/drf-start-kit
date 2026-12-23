from django.apps import AppConfig


class IdentityConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.identity"

    def ready(self):
        from django.db.models.signals import post_migrate

        post_migrate.connect(_ensure_default_groups_on_migrate, sender=self)


def _ensure_default_groups_on_migrate(sender, using, **kwargs):
    """Create the seeded ``MEMBER`` / ``ADMIN`` groups after a deploy.

    One of the sanctioned ``post_migrate`` receivers (see AGENTS.md): a fresh
    deployment runs ``manage.py migrate`` and nothing else, and
    :func:`apps.user.services.ensure_root_user` assigns the root account by
    fixed group ``pk``, so the rows must exist without a manual command.
    Idempotent, and it creates the permission rows it needs itself.
    """
    if using != "default":
        return

    from .services import ensure_default_groups

    ensure_default_groups()
