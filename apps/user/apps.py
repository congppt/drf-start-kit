from django.apps import AppConfig


class UserConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.user"

    def ready(self):
        from django.db.models.signals import post_migrate

        post_migrate.connect(_ensure_root_user_on_migrate, sender=self)


def _ensure_root_user_on_migrate(sender, using, **kwargs):
    """Bootstrap the root account after a deploy.

    One of the sanctioned ``post_migrate`` receivers (see AGENTS.md):
    ``entrypoint.sh`` and the compose ``migrate`` service run ``manage.py
    migrate`` and nothing else, so without it a fresh deployment has no account
    to log in with.

    The account is this app's; its unit is not. ``apps.department`` places it
    with its own receiver, which calls :func:`ensure_root_user` first, so the
    two do not depend on ``INSTALLED_APPS`` order and either works alone.
    """
    if using != "default":
        return

    from .services import ensure_root_user

    ensure_root_user()
