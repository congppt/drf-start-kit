"""S3-compatible django-storages backend with dual-endpoint signing."""

from __future__ import annotations

import os
import threading
from collections.abc import Sequence
from datetime import timedelta
from typing import Any
from urllib.parse import urlencode, urlparse

from botocore.exceptions import ClientError
from storages.backends.s3 import S3Storage
from storages.utils import clean_name

from django.utils.encoding import filepath_to_uri
from extensions.storage.contracts import ObjectMetadata


class S3ObjectStorage(S3Storage):
    """
    Path-style S3 storage that signs browser URLs against ``sign_endpoint_url``.

    ``endpoint_url`` stays the internal API (Compose service host). ``url()`` uses
    ``custom_domain`` / ``sign_endpoint_url`` for browser-facing hosts. Direct
    uploads and private downloads use ``presign_upload`` / ``presign_download``.

    Object key layout is owned by the caller (e.g. the attachment app), not this
    backend.

    Implements ``ObjectStorageCapabilities``.
    """

    def __init__(self, **settings):
        super().__init__(**settings)
        self._signed_connections = threading.local()

    def get_default_settings(self):
        return super().get_default_settings() | {
            "sign_endpoint_url": None,
        }

    def __getstate__(self):
        state = super().__getstate__()
        state.pop("_signed_connections", None)
        return state

    def __setstate__(self, state):
        super().__setstate__(state)
        self._signed_connections = threading.local()

    @property
    def signed_connection(self):
        connection = getattr(self._signed_connections, "connection", None)
        if connection is None:
            session = self._create_session()
            self._signed_connections.connection = session.resource(
                "s3",
                region_name=self.region_name,
                use_ssl=self.use_ssl,
                endpoint_url=self.sign_endpoint_url or self.endpoint_url,
                config=self.client_config,
                verify=self.verify,
            )
        return self._signed_connections.connection

    @staticmethod
    def _expires_seconds(expire: int | timedelta | None, default: int) -> int:
        if expire is None:
            return default
        if isinstance(expire, timedelta):
            return int(expire.total_seconds())
        return int(expire)

    def url(self, name, parameters=None, expire=None, http_method=None):
        """
        Permanent browser URL via ``custom_domain`` when set.

        Private / time-limited access belongs on ``presign_download`` — callers
        that need signatures should not use ``url()``.
        """
        name = self._normalize_name(clean_name(name))
        params = parameters.copy() if parameters else {}

        if self.custom_domain:
            return "{}//{}/{}{}".format(
                self.url_protocol,
                self.custom_domain,
                filepath_to_uri(name),
                "?{}".format(urlencode(params)) if params else "",
            )

        # No custom domain: fall back to a signed GET against the sign endpoint.
        return self.presign_download(name, expire=expire, parameters=params)

    def presign_upload(self, name: str, expire: int | timedelta | None = None) -> str:
        name = self._normalize_name(clean_name(name))
        return self.signed_connection.meta.client.generate_presigned_url(
            "put_object",
            Params={"Bucket": self.bucket_name, "Key": name},
            ExpiresIn=self._expires_seconds(expire, self.querystring_expire),
        )

    def presign_download(
        self,
        name: str,
        expire: int | timedelta | None = None,
        *,
        parameters: dict[str, Any] | None = None,
    ) -> str:
        name = self._normalize_name(clean_name(name))
        params = parameters.copy() if parameters else {}
        params["Bucket"] = self.bucket_name
        params["Key"] = name
        return self.signed_connection.meta.client.generate_presigned_url(
            "get_object",
            Params=params,
            ExpiresIn=self._expires_seconds(expire, self.querystring_expire),
        )

    def metadata(self, name: str) -> ObjectMetadata | None:
        name = self._normalize_name(clean_name(name))
        try:
            response = self.connection.meta.client.head_object(
                Bucket=self.bucket_name,
                Key=name,
            )
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code in {"404", "NoSuchKey", "NotFound"} or status == 404:
                return None
            raise
        etag = response.get("ETag")
        if isinstance(etag, str):
            etag = etag.strip('"')
        else:
            etag = None
        return ObjectMetadata(
            size=int(response["ContentLength"]),
            content_type=response.get("ContentType") or "application/octet-stream",
            etag=etag or None,
        )

    def batch_delete(self, names: Sequence[str]) -> None:
        objects = [{"Key": self._normalize_name(clean_name(name))} for name in names]
        if not objects:
            return
        client = self.connection.meta.client
        # S3 DeleteObjects accepts at most 1000 keys per request.
        for offset in range(0, len(objects), 1000):
            client.delete_objects(
                Bucket=self.bucket_name,
                Delete={"Objects": objects[offset : offset + 1000], "Quiet": True},
            )


def build_s3_object_storage_options() -> dict[str, Any]:
    """Stock S3 OPTIONS plus ``sign_endpoint_url`` for ``S3ObjectStorage``."""
    from extensions.config.storage.s3 import build_s3_storage_options

    options = build_s3_storage_options()
    public_url = os.getenv("STORAGE__PUBLIC_URL") or options["endpoint_url"]
    parsed_public = urlparse(public_url)
    return {
        **options,
        "sign_endpoint_url": f"{parsed_public.scheme}://{parsed_public.netloc}",
    }
