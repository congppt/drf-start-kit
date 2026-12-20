from django.apps import AppConfig

from apps.shared_kernel.registries import register_choices


class DepartmentConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.department"

    def ready(self):
        from django.db.models.signals import post_migrate

        from .models import DepartmentStatus

        register_choices(DepartmentStatus)
