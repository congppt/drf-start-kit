from django.apps import AppConfig


class IdentityConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "identity"

    def ready(self):
        from django.db.models.signals import post_migrate

        post_migrate.connect(_ensure_default_groups_on_migrate, sender=self)


def _ensure_default_groups_on_migrate(sender, using, **kwargs):
    if using != "default":
        return
    from identity.services import ensure_default_groups

    ensure_default_groups()
