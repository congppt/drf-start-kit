"""Delete ``FileAsset`` rows / clear attachments on a record field."""

import logging

from django.contrib.contenttypes.models import ContentType
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import QuerySet
from extensions.storage import ObjectStorageCapabilities

from ..models import FileAsset, FileAttachment, FileAttachmentMixin

logger = logging.getLogger(__name__)


def delete_assets(queryset: QuerySet[FileAsset]) -> int:
    """
    ``DELETE`` a ``FileAsset`` queryset after capturing paths for storage cleanup.

    Runs in ``transaction.atomic()`` (nested → savepoint) so storage ``on_commit``
    cleanup is tied to the outermost commit. ``queryset.model`` must be ``FileAsset``.
    """
    if queryset.model is not FileAsset:
        raise TypeError(f"expected FileAsset queryset, got {queryset.model.__name__}")
    with transaction.atomic():
        paths = list(queryset.values_list("path", flat=True))
        if not paths:
            return 0
        deleted, _ = queryset.delete()

        def _delete_storage_objects() -> None:
            if isinstance(default_storage, ObjectStorageCapabilities):
                try:
                    default_storage.batch_delete(paths)
                except Exception as exc:
                    logger.error(
                        "Failed to batch-delete storage objects",
                        extra={"count": len(paths), "error": str(exc)},
                    )
                return
            for path in paths:
                try:
                    default_storage.delete(path)
                except Exception as exc:
                    logger.error(
                        "Failed to delete storage object",
                        extra={"path": path, "error": str(exc)},
                    )

        transaction.on_commit(_delete_storage_objects)
    return deleted


def clear_attachments(instance: FileAttachmentMixin, field_name: str) -> int:
    """
    Remove every attachment of ``field_name`` on ``instance`` and delete orphaned
    ``FileAsset`` rows (storage objects after commit).

    Resolves ``ContentType`` from ``instance``; callers do not pass it.
    """
    content_type = ContentType.objects.get_for_model(instance, for_concrete_model=False)
    attachments = FileAttachment.objects.filter(
        content_type=content_type,
        object_id=str(instance.pk),
        field_name=field_name,
    )
    with transaction.atomic():
        asset_ids = list(attachments.values_list("file_id", flat=True))
        deleted, _ = attachments.delete()
        if asset_ids:
            delete_assets(FileAsset.objects.filter(pk__in=asset_ids, attachments__isnull=True))
    return deleted
