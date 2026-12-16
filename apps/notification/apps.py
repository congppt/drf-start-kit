from django.apps import AppConfig

from apps.shared_kernel.registries import register_choices


class NotificationConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.notification"

    def ready(self):
        from .models import NotificationCategory

        register_choices(NotificationCategory)
