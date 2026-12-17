"""Cross-cloud capabilities beyond Django's ``Storage`` API."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True)
class ObjectMetadata:
    size: int
    content_type: str
    etag: str | None = None


@runtime_checkable
class ObjectStorageCapabilities(Protocol):
    """
    Optional object-store capabilities (S3 / Azure / GCS, …).

    Concrete backends still subclass Django ``Storage`` for ``save`` / ``open`` /
    ``delete`` / ``exists`` / ``size`` / ``url``. This protocol covers direct
    client upload and object metadata that the stock Storage API does not unify.

    Which metadata fields an app validates is up to the caller — backends only
    report what the store returns.
    """

    def presign_upload(self, name: str, expire: int | timedelta | None = None) -> str:
        """Return a browser-facing URL the client may HTTP PUT ``name`` to."""
        ...

    def presign_download(
        self,
        name: str,
        expire: int | timedelta | None = None,
        *,
        parameters: dict[str, Any] | None = None,
    ) -> str:
        """Return a short-lived URL to download ``name`` (optional response overrides)."""
        ...

    def metadata(self, name: str) -> ObjectMetadata | None:
        """Return object metadata for ``name``, or ``None`` when missing."""
        ...

    def batch_delete(self, names: Sequence[str]) -> None:
        """Delete many objects; backends may batch (e.g. S3 ``DeleteObjects``)."""
        ...
