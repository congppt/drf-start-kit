"""OPTIONS builder for stock ``storages.backends.s3.S3Storage``."""

from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlparse


def build_s3_storage_options() -> dict[str, Any]:
    """
    OPTIONS for stock ``storages.backends.s3.S3Storage``.

    Reads ``STORAGE__*`` from the process environment here (not ``env.py``) so
    backend-specific keys stay out of the shared env module.

    Remote object storage: endpoint, credentials, and bucket are required at
    settings load — not deferred to a readiness probe.
    """
    endpoint = os.getenv("STORAGE__ENDPOINT")
    access_key = os.getenv("STORAGE__ACCESS_KEY")
    secret_key = os.getenv("STORAGE__SECRET_KEY")
    bucket = os.getenv("STORAGE__BUCKET")
    secure = os.getenv("STORAGE__SECURE", "false").lower() in {"1", "true", "yes"}
    region = os.getenv("STORAGE__REGION", "us-east-1")

    missing = [
        name
        for name, value in {
            "STORAGE__ENDPOINT": endpoint,
            "STORAGE__ACCESS_KEY": access_key,
            "STORAGE__SECRET_KEY": secret_key,
            "STORAGE__BUCKET": bucket,
        }.items()
        if not value
    ]
    if missing:
        raise EnvironmentError("S3 storage BACKEND requires " + ", ".join(missing))

    scheme = "https" if secure else "http"
    endpoint_url = f"{scheme}://{endpoint}"
    public_url = os.getenv("STORAGE__PUBLIC_URL") or endpoint_url
    parsed_public = urlparse(public_url)
    if not parsed_public.netloc:
        raise EnvironmentError("STORAGE__PUBLIC_URL must include a host, e.g. http://localhost:9000")

    return {
        "access_key": access_key,
        "secret_key": secret_key,
        "bucket_name": bucket,
        "endpoint_url": endpoint_url,
        "region_name": region,
        "addressing_style": "path",
        "signature_version": "s3v4",
        "default_acl": None,
        "file_overwrite": True,
        # Permanent URLs via custom_domain; private reads use ``presign_download``.
        "querystring_auth": False,
        "custom_domain": f"{parsed_public.netloc}/{bucket}",
        "url_protocol": f"{parsed_public.scheme}:",
    }
