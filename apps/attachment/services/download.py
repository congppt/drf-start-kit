"""Read access: browser URLs and opening stored objects."""

from urllib.parse import quote

from django.core.files.storage import default_storage
from extensions.storage import ObjectStorageCapabilities

from ..models import FileAsset


def get_asset_download_url(asset: FileAsset) -> str:
    """A URL a browser can open: the permanent public URL, or a short-lived signed one."""
    if not asset.is_public:
        quoted_name = quote(asset.name)
        parameters = {
            "ResponseContentType": asset.content_type or "application/octet-stream",
            "ResponseContentDisposition": f"attachment; filename*=UTF-8''{quoted_name}",
        }
        if isinstance(default_storage, ObjectStorageCapabilities):
            return default_storage.presign_download(asset.path, expire=600, parameters=parameters)
        try:
            return default_storage.url(asset.path, parameters=parameters, expire=600)
        except TypeError:
            pass
    return default_storage.url(asset.path)


def download_asset(asset: FileAsset):
    """
    Open the storage object of ``asset`` as a Django file.

    The caller must close it when done, for example::

        with download_asset(asset) as body:
            data = body.read()
    """
    return default_storage.open(asset.path)
