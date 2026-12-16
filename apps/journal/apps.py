from django.apps import AppConfig

from apps.shared_kernel.registries import register_choices


class JournalConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.journal"

    def ready(self):
        from .models import LogLevel

        register_choices(LogLevel)
