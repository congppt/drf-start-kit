"""Build Django email settings by ``EMAIL_BACKEND`` path."""

from __future__ import annotations

import os
from typing import Any


def build_email_config(backend: str) -> dict[str, Any]:
    """
    Build remaining Django email settings for an ``EMAIL_BACKEND`` path.

    Reads ``EMAIL__*`` from the process environment here (not ``env.py``) so
    backend-specific keys stay out of the shared env module.
    """
    from_email = os.getenv("EMAIL__FROM", "noreply@example.com")

    match backend:
        case "django.core.mail.backends.console.EmailBackend" | "django.core.mail.backends.locmem.EmailBackend":
            return {
                "DEFAULT_FROM_EMAIL": from_email,
            }
        case "django.core.mail.backends.smtp.EmailBackend":
            return {
                "EMAIL_HOST": os.getenv("EMAIL__HOST", ""),
                "EMAIL_PORT": int(os.getenv("EMAIL__PORT", "587")),
                "EMAIL_HOST_USER": os.getenv("EMAIL__HOST_USER", ""),
                "EMAIL_HOST_PASSWORD": os.getenv("EMAIL__HOST_PASSWORD", ""),
                "EMAIL_USE_TLS": os.getenv("EMAIL__USE_TLS", "true").lower() in {"1", "true", "yes"},
                "DEFAULT_FROM_EMAIL": from_email,
            }
        case _:
            raise EnvironmentError(
                f"No email config builder registered for EMAIL_BACKEND {backend!r}"
            )
