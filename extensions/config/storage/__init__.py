"""Dispatch ``STORAGES[...]['OPTIONS']`` builders by ``BACKEND`` path."""

from __future__ import annotations

from typing import Any


def build_storage_options(backend: str) -> dict[str, Any]:
    """
    Build OPTIONS for a ``STORAGES`` entry from its ``BACKEND`` path.

    Built-in backends are handled here. Custom backends supply their own builder
    (imported only for that case). Remote backends raise ``EnvironmentError`` at
    settings load when required env is missing.
    """
    match backend:
        case "django.core.files.storage.FileSystemStorage":
            return {}
        case "storages.backends.s3.S3Storage":
            from extensions.config.storage.s3 import build_s3_storage_options

            return build_s3_storage_options()
        case "extensions.storage.backends.s3.S3ObjectStorage":
            from extensions.storage.backends.s3 import build_s3_object_storage_options

            return build_s3_object_storage_options()
        case _:
            raise EnvironmentError(
                f"No storage OPTIONS builder registered for BACKEND {backend!r}"
            )
