"""Concrete django-storages backends that implement ``ObjectStorageCapabilities``."""

from extensions.storage.backends.s3 import S3ObjectStorage

__all__ = ["S3ObjectStorage"]
