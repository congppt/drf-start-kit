from django.apps import AppConfig

from apps.shared_kernel.registries import PROBE_TIMEOUT_SECONDS, register_check


def _check_minio() -> bool | None:
    from integrations.minio import minio

    return minio.health_check(timeout=PROBE_TIMEOUT_SECONDS)


class AttachmentConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.attachment"

    def ready(self):
        register_check("minio", _check_minio)
