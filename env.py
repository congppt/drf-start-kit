import base64
import binascii
import os
from collections.abc import Callable
from urllib.parse import parse_qs, urlparse

from dotenv import load_dotenv

load_dotenv()


__ENV = os.getenv("ENV", "LOCAL").upper()
_VALID_ENVS = frozenset({"LOCAL", "STAGING", "PRODUCTION"})
if __ENV not in _VALID_ENVS:
    raise EnvironmentError(f"ENV must be one of {sorted(_VALID_ENVS)}, got {__ENV!r}")

IS_LOCAL = __ENV == "LOCAL"
IS_STAGING = __ENV == "STAGING"
IS_PRODUCTION = __ENV == "PRODUCTION"


def _db_url_options(query: str) -> dict[str, str]:
    if not query:
        return {}
    return {key: values[0] for key, values in parse_qs(query).items() if values}


DB_URL = os.getenv("DB_URL")
if not DB_URL:
    raise EnvironmentError("DB_URL is not configured")
__parsed_db_url = urlparse(DB_URL)
DB_HOST = __parsed_db_url.hostname
DB_PORT = __parsed_db_url.port
DB_USER = __parsed_db_url.username
DB_PASSWORD = __parsed_db_url.password
DB_NAME = __parsed_db_url.path.lstrip("/")
DB_OPTIONS = _db_url_options(__parsed_db_url.query)

# Only needed for data migration
LEGACY_DB_URL = os.getenv("LEGACY_DB_URL", "")

REDIS_URL = os.getenv("REDIS_URL")
if not REDIS_URL and not IS_LOCAL:
    raise EnvironmentError("REDIS_URL is not configured")

MINIO_ENDPOINT = os.getenv("MINIO__ENDPOINT")
MINIO_ACCESS_KEY = os.getenv("MINIO__ACCESS_KEY")
MINIO_SECRET_KEY = os.getenv("MINIO__SECRET_KEY")
MINIO_PUBLIC_BUCKET = os.getenv("MINIO__PUBLIC_BUCKET")
MINIO_PRIVATE_BUCKET = os.getenv("MINIO__PRIVATE_BUCKET")
MINIO_SECURE = os.getenv("MINIO__SECURE", "false").lower() in {"1", "true", "yes"}
_default_minio_scheme = "https" if MINIO_SECURE else "http"
MINIO_PUBLIC_URL = os.getenv("MINIO__PUBLIC_URL", f"{_default_minio_scheme}://{MINIO_ENDPOINT}")
MINIO_REGION = os.getenv("MINIO__REGION", "us-east-1")

SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    raise EnvironmentError("SECRET_KEY is not configured")

LANGUAGE_CODE = os.getenv("LANGUAGE_CODE", "vi")

ALLOWED_HOSTS = os.getenv("ALLOWED_HOSTS", "*").split(",") if not IS_LOCAL else []

HUEY_WORKERS = int(os.getenv("HUEY_WORKERS", "6"))
if HUEY_WORKERS < 1:
    raise EnvironmentError("HUEY_WORKERS must be at least 1")

# Per Gunicorn process (sync worker ≈ one concurrent request). Safety overhead
DB_POOL_MIN_SIZE = 1
DB_POOL_MAX_SIZE = 4

LOG_RETENTION = int(os.getenv("LOG_RETENTION", "60"))

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:3000").rstrip("/")
# FRONTEND_URL might include context root(`https://example.com/example`); CORS only compares origin
__parsed_frontend_url = urlparse(FRONTEND_URL)
FRONTEND_ORIGIN = f"{__parsed_frontend_url.scheme}://{__parsed_frontend_url.netloc}"


def read_context_root(getenv: Callable[[str, str | None], str | None] = os.getenv) -> str:
    """Normalize CONTEXT_ROOT to a leading slash and no trailing slash.

    Empty or "/" means the API is served at /api/. Other values are prefixed:
    snapshift -> /snapshift, so routes live at /snapshift/api/.
    """
    value = (getenv("CONTEXT_ROOT", None) or "").strip()
    if not value or value == "/":
        return ""
    prefixed = value if value.startswith("/") else f"/{value}"
    return prefixed.rstrip("/")


CONTEXT_ROOT = read_context_root()


def read_root_credentials(getenv: Callable[[str, str | None], str | None] = os.getenv) -> tuple[str, str]:
    username = (getenv("ROOT_USERNAME", None) or "").strip()
    password_b64 = (getenv("ROOT_PASSWORD", None) or "").strip()
    if not username:
        raise EnvironmentError("ROOT_USERNAME is not configured")
    if not password_b64:
        raise EnvironmentError("ROOT_PASSWORD is not configured")
    try:
        password = base64.b64decode(password_b64, validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError) as exc:
        raise EnvironmentError("ROOT_PASSWORD must be valid base64") from exc
    if not password:
        raise EnvironmentError("ROOT_PASSWORD decodes to an empty password")
    return username, password


ROOT_USERNAME, ROOT_PASSWORD = read_root_credentials()
OVERRIDE_ROOT = os.getenv("OVERRIDE_ROOT", "false").lower() in {"1", "true", "yes"}

# JSON seed for missing SystemSetting rows (post_migrate). Empty → skip ensure.
SYSTEM_SETTINGS_PATH = (os.getenv("SYSTEM_SETTINGS_PATH", "") or "").strip()

EMAIL_HOST = os.getenv("EMAIL__HOST", "")
EMAIL_PORT = int(os.getenv("EMAIL__PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL__HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL__HOST_PASSWORD", "")
EMAIL_USE_TLS = os.getenv("EMAIL__USE_TLS", "true").lower() in {"1", "true", "yes"}
EMAIL_FROM = os.getenv("EMAIL__FROM", "noreply@example.com")
