from django.apps import AppConfig


class UserConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.user"

    def ready(self):
        from django.db.models.signals import post_migrate
        from rest_framework_simplejwt.authentication import default_user_authentication_rule

        from apps.identity.auth_policy import register_authentication_rule

        # This app owns ``is_active``, so it contributes the account half of
        # identity's login gate.
        register_authentication_rule(default_user_authentication_rule)
        post_migrate.connect(_ensure_root_user_on_migrate, sender=self)


def _ensure_root_user_on_migrate(sender, using, **kwargs):
    """Bootstrap the root account after a deploy."""
    if using != "default":
        return

    from .services import ensure_root_user

    ensure_root_user()
