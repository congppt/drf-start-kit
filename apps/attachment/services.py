import mimetypes
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta

from django.conf import settings
from django.core.files import File
from django.db import transaction
from urllib3 import BaseHTTPResponse

from integrations.minio import minio
from utils.log import logger

from .models import FileAsset, FileAttachment, FileAttachmentMixin, UploadStatus

_DEFAULT_CONTENT_TYPE = "application/octet-stream"
_CONTENT_TYPE_MAX_LENGTH = FileAsset._meta.get_field("content_type").max_length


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


def upload_asset(
    file: File,
    owner: str,
    *,
    is_public: bool = False,
    status: UploadStatus = UploadStatus.PENDING,
    content_type: str | None = None,
) -> FileAsset:
    """
    Upload ``file`` to MinIO from the server and create its ``FileAsset`` row.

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
        id=uuid.uuid4(),
        name=name,
        content_type=content_type,
        size=file.size,
        is_public=is_public,
        owner=owner,
        status=status,
    )
    # Store the same content type on the object, which FileAssetInputSerializer checks.
    minio.upload(file, asset.id, is_public=is_public, content_type=content_type)
    try:
        asset.save(force_insert=True)
    except Exception:
        errors = minio.delete([asset.id], is_public=is_public)
        if errors:
            logger.error("Failed to delete MinIO object after a failed upload", extra={"asset_id": str(asset.id)})
        raise
    return asset


def request_presigned_upload(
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
    url = minio.presigned_upload(
        asset.id,
        timedelta(seconds=settings.FILE_ORPHANED_INTERVAL + 60),
        is_public=is_public,
    )
    return asset, url


def get_upload_expires_at(asset: FileAsset) -> datetime:
    """When a pending asset becomes eligible for ``minio_garbage_collect``."""
    return asset.created_at + timedelta(seconds=settings.FILE_ORPHANED_INTERVAL)


def get_asset_url(asset: FileAsset) -> str:
    """A URL a browser can open: the permanent public URL, or a short-lived presigned one."""
    if asset.is_public:
        return minio.get_public_url(asset.id)
    return minio.presigned_download(asset.id, asset.name)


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


def download_asset(asset: FileAsset) -> BaseHTTPResponse:
    """
    Open the MinIO object of ``asset`` as a stream.

    The caller must release the connection when done, for example::

        response = download_asset(asset)
        try:
            data = response.read()
        finally:
            response.close()
            response.release_conn()
    """
    return minio.download(asset.id, is_public=asset.is_public)


def download_attachment(attachment: FileAttachment) -> BaseHTTPResponse:
    """Open the file of ``attachment`` as a stream; release it as for ``download_asset``."""
    return download_asset(attachment.file)


def delete_assets(assets: Sequence[FileAsset]) -> int:
    """Delete file rows now, and their MinIO objects after the transaction commits."""
    public_ids = [asset.id for asset in assets if asset.is_public]
    private_ids = [asset.id for asset in assets if not asset.is_public]
    ids = [asset.id for asset in assets]
    if not ids:
        return 0

    deleted, _ = FileAsset.objects.filter(id__in=ids).delete()

    def _delete_minio_objects() -> None:
        errors = minio.delete(public_ids, is_public=True)
        if errors:
            logger.error("Failed to delete public MinIO objects", extra={"errors": [str(e) for e in errors]})
        errors = minio.delete(private_ids, is_public=False)
        if errors:
            logger.error("Failed to delete private MinIO objects", extra={"errors": [str(e) for e in errors]})

    transaction.on_commit(_delete_minio_objects)
    return deleted


def delete_asset(asset: FileAsset) -> None:
    delete_assets([asset])


def delete_attachments(attachments: Sequence[FileAttachment]) -> int:
    """
    Unlink attachments and delete the files no other attachment still uses.

    MinIO objects are removed after the transaction commits. Returns the number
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
