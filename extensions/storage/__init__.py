"""Object storage contracts and backends used by ``STORAGES``."""

from extensions.storage.backends import S3ObjectStorage
from extensions.storage.contracts import ObjectMetadata, ObjectStorageCapabilities

__all__ = [
    "ObjectMetadata",
    "ObjectStorageCapabilities",
    "S3ObjectStorage",
]
