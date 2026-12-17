import mimetypes
import os
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from urllib.parse import quote

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.files import File
from django.core.files.storage import default_storage
from django.db import transaction
from django.utils.translation import gettext_lazy as _
from extensions.exceptions.presentation import ValidationError
from utils.log import logger

from .models import FileAsset, FileAttachment, FileAttachmentMixin, UploadStatus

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


def _object_key(asset_id: str, *, is_public: bool) -> str:
    """Attachment-owned key layout inside the media bucket."""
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


def verify_stored_asset(asset: FileAsset) -> None:
    """
    Confirm the object exists in storage and matches the ``FileAsset`` row.

    Prefers ``metadata`` when the backend implements ``ObjectStorageCapabilities``;
    otherwise falls back to Django ``exists`` / ``size``. Which fields to compare
    is an attachment concern, not the storage backend's.
    """
    key = _object_key(asset.id, is_public=asset.is_public)
    fetch_metadata = getattr(default_storage, "metadata", None)
    if callable(fetch_metadata):
        meta = fetch_metadata(key)
        if meta is None:
            raise ValidationError(_("We could not find the uploaded file."))
        if meta.size != asset.size:
            raise ValidationError(_("The uploaded file is invalid. Please upload it again."))
        if meta.content_type != asset.content_type:
            raise ValidationError(_("This file type is not supported. Please upload another file."))
        return

    if not default_storage.exists(key):
        raise ValidationError(_("We could not find the uploaded file."))
    if default_storage.size(key) != asset.size:
        raise ValidationError(_("The uploaded file is invalid. Please upload it again."))


def upload_asset(
    file: File,
    owner: str,
    *,
    is_public: bool = False,
    status: UploadStatus = UploadStatus.PENDING,
    content_type: str | None = None,
) -> FileAsset:
    """
    Upload ``file`` to object storage from the server and create its ``FileAsset`` row.

    Pass ``content_type`` once the caller has verified the content (for example
    with ``extensions.validators.FileTypeValidator``); otherwise it is read from the upload.

    The object is stored first and the row saved after; if saving the row fails,
    the object is removed again. The asset starts ``PENDING`` by default, so it
    is garbage-collected unless something links it to a record (which marks it
    ``READY``). Pass ``status=UploadStatus.READY`` for a file kept on its own.
    """
    name = file.name.rsplit("/", 1)[-1] if file.name else str(uuid.uuid4())
    content_type = content_type or _get_content_type(file, name)
    asset = FileAsset(
        name=name,
        content_type=content_type,
        size=file.size,
        is_public=is_public,
        owner=owner,
        status=status,
    )
    key = _object_key(asset.id, is_public=is_public)
    # django-storages reads ``content.content_type`` when writing the object.
    file.content_type = content_type
    default_storage.save(key, file)
    try:
        asset.save(force_insert=True)
    except Exception:
        try:
            default_storage.delete(key)
        except Exception:
            logger.error("Failed to delete storage object after a failed upload", extra={"asset_id": key})
        raise
    return asset


def request_client_upload(
    name: str,
    size: int,
    owner: str,
    *,
    is_public: bool = False,
) -> tuple[FileAsset, str]:
    """
    Create a pending ``FileAsset`` and a URL the client PUTs the file to.

    The client must send the returned asset's ``content_type`` as its
    ``Content-Type`` header; ``FileAssetInputSerializer`` checks it, and the
    size, against the stored object when the file is linked. The URL is valid
    as long as the asset is (see ``get_upload_expires_at``) plus a short grace.
    """
    content_type, _ = mimetypes.guess_type(name)
    asset = FileAsset.objects.create(
        name=name,
        content_type=content_type or _DEFAULT_CONTENT_TYPE,
        size=size,
        is_public=is_public,
        owner=owner,
    )
    key = _object_key(asset.id, is_public=is_public)
    presign = getattr(default_storage, "presign_upload", None)
    if not callable(presign):
        raise ImproperlyConfigured(
            f"{default_storage.__class__.__name__} does not support client uploads"
        )
    url = presign(key, expire=timedelta(seconds=settings.FILE_ORPHANED_INTERVAL + 60))
    return asset, url


def get_upload_expires_at(asset: FileAsset) -> datetime:
    """When a pending asset becomes eligible for ``storage_garbage_collect``."""
    return asset.created_at + timedelta(seconds=settings.FILE_ORPHANED_INTERVAL)


def get_asset_url(asset: FileAsset) -> str:
    """A URL a browser can open: the permanent public URL, or a short-lived signed one."""
    key = _object_key(asset.id, is_public=asset.is_public)
    if not asset.is_public:
        quoted_name = quote(asset.name)
        parameters = {
            "ResponseContentType": asset.content_type or _DEFAULT_CONTENT_TYPE,
            "ResponseContentDisposition": f"attachment; filename*=UTF-8''{quoted_name}",
        }
        presign = getattr(default_storage, "presign_download", None)
        if callable(presign):
            return presign(key, expire=600, parameters=parameters)
        try:
            return default_storage.url(key, parameters=parameters, expire=600)
        except TypeError:
            pass
    return default_storage.url(key)


def link_files(
    instance: FileAttachmentMixin,
    field_name: str,
    files: Sequence[FileAsset],
    *,
    replace: bool = False,
) -> None:
    """
    Attach ``files`` to ``instance`` under ``field_name`` and mark them ``READY``.

    A file already attached there is kept as is. With ``replace``, attachments of
    the field that are not in ``files`` are removed with their files.
    """
    current = list(instance.attachments.filter(field_name=field_name))
    attached_ids = {attachment.file_id for attachment in current}
    file_ids = {file.pk for file in files}
    with transaction.atomic():
        if replace:
            delete_attachments([attachment for attachment in current if attachment.file_id not in file_ids])
        for file in files:
            if file.pk not in attached_ids:
                instance.attachments.create(file=file, field_name=field_name)
            if file.status != UploadStatus.READY:
                file.status = UploadStatus.READY
                file.save(update_fields=["status"])


def download_asset(asset: FileAsset):
    """
    Open the storage object of ``asset`` as a Django file.

    The caller must close it when done, for example::

        with download_asset(asset) as body:
            data = body.read()
    """
    return default_storage.open(_object_key(asset.id, is_public=asset.is_public))


def download_attachment(attachment: FileAttachment):
    """Open the file of ``attachment``; close it as for ``download_asset``."""
    return download_asset(attachment.file)


def delete_assets(assets: Sequence[FileAsset]) -> int:
    """Delete file rows now, and their storage objects after the transaction commits."""
    keys = [_object_key(asset.id, is_public=asset.is_public) for asset in assets]
    ids = [asset.id for asset in assets]
    if not ids:
        return 0

    deleted, _ = FileAsset.objects.filter(id__in=ids).delete()

    def _delete_storage_objects() -> None:
        for key in keys:
            try:
                default_storage.delete(key)
            except Exception as exc:
                logger.error(
                    "Failed to delete storage object",
                    extra={"key": key, "error": str(exc)},
                )

    transaction.on_commit(_delete_storage_objects)
    return deleted


def delete_asset(asset: FileAsset) -> None:
    delete_assets([asset])


def delete_attachments(attachments: Sequence[FileAttachment]) -> int:
    """
    Unlink attachments and delete the files no other attachment still uses.

    Storage objects are removed after the transaction commits. Returns the number
    of attachments deleted.
    """
    attachment_ids = [attachment.pk for attachment in attachments]
    if not attachment_ids:
        return 0

    with transaction.atomic():
        asset_ids = {attachment.file_id for attachment in attachments}
        deleted, _ = FileAttachment.objects.filter(pk__in=attachment_ids).delete()
        orphaned = list(FileAsset.objects.filter(id__in=asset_ids, attachments__isnull=True).only("id", "is_public"))
        delete_assets(orphaned)
    return deleted


def delete_attachment(attachment: FileAttachment) -> None:
    delete_attachments([attachment])
