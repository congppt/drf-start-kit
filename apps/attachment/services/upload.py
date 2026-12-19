"""Upload and claim ``FileAsset`` rows (server upload, client upload, link)."""

import logging
import mimetypes
import os
import uuid
from collections.abc import Sequence
from datetime import timedelta

from rest_framework.exceptions import PermissionDenied

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ImproperlyConfigured
from django.core.files import File
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils.translation import gettext_lazy as _
from extensions.audit import PerformedBy, extract_actor_identifier
from extensions.exceptions.application import Conflict
from extensions.storage import ObjectStorageCapabilities

from ..models import FileAsset, FileAttachment, FileAttachmentMixin, UploadStatus
from .delete import clear_attachments

logger = logging.getLogger(__name__)

_DEFAULT_CONTENT_TYPE = "application/octet-stream"
_CONTENT_TYPE_MAX_LENGTH = FileAsset._meta.get_field("content_type").max_length


def _storage_prefix(env_name: str, default: str) -> str:
    """Normalize a key prefix from env (shared with Compose / CLI)."""
    value = (os.getenv(env_name) or default).strip().lstrip("/")
    if not value:
        raise EnvironmentError(f"{env_name} must not be empty")
    return value if value.endswith("/") else f"{value}/"


_PUBLIC_PREFIX = _storage_prefix("STORAGE__PUBLIC_PREFIX", "public/")
_PRIVATE_PREFIX = _storage_prefix("STORAGE__PRIVATE_PREFIX", "private/")


def _build_path(asset_id: str, *, is_public: bool) -> str:
    """Build the storage object path once at upload; persist it on ``FileAsset.path``."""
    prefix = _PUBLIC_PREFIX if is_public else _PRIVATE_PREFIX
    return f"{prefix}{asset_id}"


def _get_content_type(file: File, name: str) -> str:
    """
    Read the content type the upload's own header declares (``UploadedFile``).

    Fall back to the file name's extension when the header is missing, generic
    or too long to store, as for a plain ``File`` read from disk.
    """
    declared = (getattr(file, "content_type", None) or "").strip().lower()
    if declared and declared != _DEFAULT_CONTENT_TYPE and len(declared) <= _CONTENT_TYPE_MAX_LENGTH:
        return declared
    guessed, _ = mimetypes.guess_type(name)
    return guessed or _DEFAULT_CONTENT_TYPE


# Server upload -----------------------------------------------------------------------------------------------------


def upload_asset(
    file: File,
    *,
    performed_by: PerformedBy,
    is_public: bool = False,
    status: UploadStatus = UploadStatus.PENDING,
) -> FileAsset:
    """
    Upload ``file`` to object storage from the server and create its ``FileAsset`` row.

    Content type is taken from the upload (or guessed from the name). The object
    is stored first and the row saved after; if saving the row fails, the object
    is removed again. The asset starts ``PENDING`` by default, so it is
    garbage-collected unless something links it to a record (which marks it
    ``READY``). Pass ``status=UploadStatus.READY`` for a file kept on its own.
    ``created_by`` is taken from ``performed_by`` (required).
    """
    name = file.name.rsplit("/", 1)[-1] if file.name else uuid.uuid4().hex
    content_type = _get_content_type(file, name)
    asset = FileAsset(
        name=name,
        content_type=content_type,
        size=file.size,
        is_public=is_public,
        created_by=extract_actor_identifier(performed_by),
        status=status,
    )
    asset.path = _build_path(asset.id, is_public=is_public)
    # django-storages reads ``content.content_type`` when writing the object.
    file.content_type = content_type
    default_storage.save(asset.path, file)
    try:
        asset.save(force_insert=True)
    except Exception:
        try:
            default_storage.delete(asset.path)
        except Exception:
            logger.error("Failed to delete storage object after a failed upload", extra={"path": asset.path})
        raise
    return asset


# Client upload -----------------------------------------------------------------------------------------------------


def request_client_upload(
    name: str,
    size: int,
    *,
    performed_by: PerformedBy,
    is_public: bool = False,
) -> tuple[FileAsset, str]:
    """
    Create a pending ``FileAsset`` and a URL the client PUTs the file to.

    The client must send the returned asset's ``content_type`` as its
    ``Content-Type`` header; ``save_assets`` checks size and content type against
    storage metadata when the file is linked. The URL is valid for
    ``FILE_ORPHANED_INTERVAL`` plus a short grace. ``created_by`` is taken from
    ``performed_by`` (required). Requires ``default_storage`` to implement
    ``ObjectStorageCapabilities``.
    """
    if not isinstance(default_storage, ObjectStorageCapabilities):
        raise ImproperlyConfigured(
            f"{default_storage.__class__.__name__} does not support client uploads"
        )
    content_type, _ = mimetypes.guess_type(name)
    asset = FileAsset(
        name=name,
        content_type=content_type or _DEFAULT_CONTENT_TYPE,
        size=size,
        is_public=is_public,
        created_by=extract_actor_identifier(performed_by),
    )
    asset.path = _build_path(asset.id, is_public=is_public)
    asset.save(force_insert=True)
    url = default_storage.presign_upload(
        asset.path, expire=timedelta(seconds=settings.FILE_ORPHANED_INTERVAL + 60)
    )
    return asset, url


def _verify_stored_asset(asset: FileAsset) -> None:
    """
    Confirm the stored object matches the ``FileAsset`` row via ``metadata``.

    Only for ``ObjectStorageCapabilities`` (direct / client upload). Server
    upload through built-in storages has nothing extra to validate here.
    """
    if not isinstance(default_storage, ObjectStorageCapabilities):
        return
    meta = default_storage.metadata(asset.path)
    if meta is None:
        raise Conflict(_("We could not find the uploaded file."))
    if meta.size != asset.size:
        raise Conflict(_("The uploaded file is invalid. Please upload it again."))
    if meta.content_type != asset.content_type:
        raise Conflict(_("This file type is not supported. Please upload another file."))


def save_assets(
    *assets: FileAsset,
    performed_by: PerformedBy,
    is_public: bool = False,
) -> None:
    """
    Validate actor / visibility / storage, then mark ``assets`` ``READY``.

    File-type policy belongs in the presentation serializer. For direct upload,
    storage metadata (size / content type) is checked here. Raises
    ``PermissionDenied`` when the actor may not claim an asset, ``Conflict``
    when a stored object is missing or does not match. Status is updated in bulk.
    """
    if not assets:
        return
    actor_id = extract_actor_identifier(performed_by)
    to_update: list[FileAsset] = []
    for asset in assets:
        if asset.created_by != actor_id or asset.is_public != is_public:
            raise PermissionDenied(_("Please choose a file that you uploaded."))
        _verify_stored_asset(asset)
        if asset.status != UploadStatus.READY:
            asset.status = UploadStatus.READY
            to_update.append(asset)
    if to_update:
        FileAsset.objects.bulk_update(to_update, ["status"])


# Attachments -----------------------------------------------------------------------------------------------


def save_attachments(
    instance: FileAttachmentMixin,
    field_name: str,
    files: Sequence[FileAsset],
    *,
    performed_by: PerformedBy,
    is_public: bool = False,
    replace: bool = False,
) -> None:
    """
    Create ``FileAttachment`` rows for ``files`` under ``field_name`` and mark
    each asset ``READY`` via ``save_assets``.

    A file already attached there is kept as is. A file attached to another
    record or field raises ``Conflict``. With ``replace``, the field is cleared
    first (``clear_attachments``) then ``files`` are linked.
    """
    content_type = ContentType.objects.get_for_model(instance, for_concrete_model=False)
    object_id = str(instance.pk)
    with transaction.atomic():
        if replace:
            clear_attachments(instance, field_name)
        if not files:
            return

        file_ids = [file.pk for file in files]
        if FileAttachment.objects.filter(file_id__in=file_ids).exclude(
            content_type=content_type,
            object_id=object_id,
            field_name=field_name,
        ).exists():
            raise Conflict(_("This file is already attached to another record."))

        FileAttachment.objects.bulk_create(
            [
                FileAttachment(
                    file=asset,
                    content_type=content_type,
                    object_id=object_id,
                    field_name=field_name,
                )
                for asset in FileAsset.objects.filter(pk__in=file_ids).exclude(
                    Exists(
                        FileAttachment.objects.filter(
                            file_id=OuterRef("pk"),
                            content_type=content_type,
                            object_id=object_id,
                            field_name=field_name,
                        )
                    )
                )
            ]
        )
        save_assets(*files, is_public=is_public, performed_by=performed_by)
