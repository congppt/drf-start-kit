import contextlib
import os
import time
import uuid
from typing import Any
from urllib.parse import parse_qs

import orjson
from asgiref.sync import iscoroutinefunction, markcoroutinefunction
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.urls import Resolver404, resolve
from django.views.generic import RedirectView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.permissions import SAFE_METHODS
from rest_framework_simplejwt.tokens import AccessToken

from extensions.constants import MISSING
from extensions import viewsets
from utils.log import LOG_DIR, LOG_OPTS, LogLevel, logger

API_LOG_NAME = __name__

_SENSITIVE_KEYWORDS = frozenset(
    {
        "password",
        "token",
        "secret",
        "api_key",
        "apikey",
        "credential",
        "authorization",
        "access",
        "refresh",
    }
)

_CORRELATION_HEADERS = (
    "idempotency-key",
    "x-correlation-id",
    "traceparent",
)

_WHITELIST_VIEW_CLASSES = (
    RedirectView,
    SpectacularAPIView,
    SpectacularSwaggerView,
)


def _is_api_log(record):
    return record["name"] == API_LOG_NAME


logger.add(
    os.path.join(LOG_DIR, "{time:YY-MM-DD}.api.json"),
    level=LogLevel.INFO,
    filter=_is_api_log,
    **LOG_OPTS,
)


def _is_sensitive_key(key: str) -> bool:
    normalized = str(key).lower()
    return any(keyword in normalized for keyword in _SENSITIVE_KEYWORDS)


def _censor(data: Any) -> Any:
    # Secrets in this API are strings (or form lists of strings). Numbers are left alone.
    if isinstance(data, dict):
        return {
            k: "[censored]" if _is_sensitive_key(k) and isinstance(v, str | list) else _censor(v)
            for k, v in data.items()
        }
    if isinstance(data, list):
        return [_censor(item) for item in data]
    return data


def whitelist(view):
    """
    Whitelist a view out of LoggingMiddleware.

    Prefer for FBVs. Classes in ``_WHITELIST_VIEW_CLASSES`` are already covered —
    wrapping them is a no-op::

        from extensions.middlewares import log

        @log.whitelist
        def liveness(request): ...
    """
    view_class = view if isinstance(view, type) else getattr(view, "cls", None) or getattr(view, "view_class", None)
    if isinstance(view_class, type) and issubclass(view_class, _WHITELIST_VIEW_CLASSES):
        return view
    view.request_log = False
    return view


class LoggingMiddleware:
    async_capable = True
    sync_capable = False

    def __init__(self, get_response):
        self.get_response = get_response
        if iscoroutinefunction(self.get_response):
            markcoroutinefunction(self)

    def _is_whitelisted(self, request) -> bool:
        try:
            match = resolve(request.path_info)
        except (Resolver404, ImproperlyConfigured):
            return False

        view = match.func
        view_class = view if isinstance(view, type) else getattr(view, "cls", None) or getattr(view, "view_class", None)
        if isinstance(view_class, type) and issubclass(view_class, _WHITELIST_VIEW_CLASSES):
            return True

        raw = viewsets.get_view_attr(view, "request_log")
        if raw is MISSING:
            return False
        return not bool(raw)

    def _extract_headers(self, request) -> dict[str, str]:
        headers = request.headers
        return {name: value for name in _CORRELATION_HEADERS if (value := headers.get(name))}

    def _extract_ip(self, request) -> str | None:
        ip_addresses = request.headers.get("x-forwarded-for")
        if ip_addresses:
            return ip_addresses.split(",")[0].strip()
        return request.META.get("REMOTE_ADDR")

    def _extract_username(self, request) -> str | None:
        username = None
        with contextlib.suppress(Exception):
            username = request.user.username
        if not username and (auth_header := request.headers.get("authorization")):
            __, raw_token = auth_header.split(" ")
            with contextlib.suppress(Exception):
                token = AccessToken(raw_token)
                username = token[settings.SIMPLE_JWT["USERNAME_CLAIM"]]
        return username

    def _extract_request_id(self, request) -> str:
        request_id = getattr(request, "request_id", None)
        if request_id:
            return request_id
        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        request.request_id = request_id
        return request_id

    def _extract_client_info(self, request) -> dict[str, Any]:
        extra = {
            "id": self._extract_request_id(request),
            "ip_address": self._extract_ip(request),
            "path": request.path,
            "query_params": _censor(request.GET.dict()),
            "method": request.method,
            "protocol": request.scheme,
            "protocol_version": request.META.get("SERVER_PROTOCOL"),
            "content_type": request.headers.get("content-type"),
            "user_agent": request.headers.get("user-agent"),
        }
        if correlation := self._extract_headers(request):
            extra["headers"] = correlation

        content_type = extra["content_type"]
        if request.method not in SAFE_METHODS and content_type:
            body = request.body
            parsed_body = "[binary]"
            try:
                if "application" in content_type or "text" in content_type:
                    parsed_body = body.decode("utf-8")
                elif "multipart" in content_type:
                    parsed_body = "[multipart form data]"
                if "json" in content_type:
                    parsed_body = orjson.loads(body)
                elif "x-www-form-urlencoded" in content_type:
                    parsed_body = parse_qs(parsed_body)
                    parsed_body = {k: v[0] if len(v) == 1 else v for k, v in parsed_body.items()}
            except (UnicodeDecodeError, orjson.JSONDecodeError):
                parsed_body = "[Failed to parse request body]"

            extra["body"] = _censor(parsed_body)
        return extra

    async def __call__(self, request):
        if self._is_whitelisted(request):
            return await self.get_response(request)

        start = time.perf_counter()
        extra = self._extract_client_info(request)
        response = await self.get_response(request)
        extra["duration"] = time.perf_counter() - start
        extra["status_code"] = response.status_code
        extra["username"] = self._extract_username(request)
        response.headers["X-Request-ID"] = extra["id"]
        logger.info("", **extra)
        return response

    def process_exception(self, request, exception):
        # Registered by Django via hasattr() in load_middleware; runs for view/render errors.
        if self._is_whitelisted(request):
            return None
        extra = self._extract_client_info(request)
        extra["username"] = self._extract_username(request)
        logger.opt(exception=exception).exception(str(exception), **extra)
        return None
