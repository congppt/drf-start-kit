import logging
from datetime import timedelta

from huey import crontab
from huey.contrib import djhuey

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import FileAsset, UploadStatus
from .services import delete_assets

logger = logging.getLogger(__name__)


@djhuey.db_periodic_task(crontab(minute="0", hour="0"))
@djhuey.lock_task("storage-garbage-collect")
def storage_garbage_collect():
    """
    Remove abandoned uploads that were never saved on a record.

    Ready files are deleted by the update that replaces or clears them.
    """
    logger.info("Starting storage garbage collection")
    cutoff = timezone.now() - timedelta(seconds=settings.FILE_ORPHANED_INTERVAL)
    qs = FileAsset.objects.filter(
        status=UploadStatus.PENDING,
        created_at__lt=cutoff,
    )

    with transaction.atomic():
        deleted = delete_assets(qs)

    logger.info("Storage garbage collection completed", extra={"deleted_count": deleted})
    return deleted
