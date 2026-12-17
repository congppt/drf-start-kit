from uuid import uuid4

from apps.shared_kernel.registries import register_check
from django.apps import AppConfig


def _check_storage() -> bool | None:
    from django.core.files.base import ContentFile
    from django.core.files.storage import default_storage

    # Compatible with any backends.
    name = f".health/{uuid4().hex}"
    try:
        default_storage.save(name, ContentFile(b"1"))
        default_storage.delete(name)
    except Exception:
        return False
    return True


class AttachmentConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.attachment"

    def ready(self):
        register_check("storage", _check_storage)
