import contextlib
import logging
from typing import Any
from urllib.parse import parse_qs

import orjson
from asgiref.sync import iscoroutinefunction, markcoroutinefunction
from django.core.exceptions import ImproperlyConfigured
from django.urls import Resolver404, resolve
from django.views.generic import RedirectView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from opentelemetry import trace
from rest_framework.permissions import SAFE_METHODS

from extensions import viewsets

logger = logging.getLogger(__name__)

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
)

_WHITELIST_VIEW_CLASSES = (
    RedirectView,
    SpectacularAPIView,
    SpectacularSwaggerView,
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


def _current_trace_id() -> str | None:
    span_context = trace.get_current_span().get_span_context()
    if span_context.is_valid:
        return format(span_context.trace_id, "032x")
    return None


def is_whitelisted(request) -> bool:
    """True when the resolved view is excluded from request logs and traces."""
    return is_whitelisted_path(request.path_info)


def is_whitelisted_path(path: str) -> bool:
    try:
        match = resolve(path)
    except (Resolver404, ImproperlyConfigured):
        return False

    view = match.func
    view_class = view if isinstance(view, type) else getattr(view, "cls", None) or getattr(view, "view_class", None)
    if isinstance(view_class, type) and issubclass(view_class, _WHITELIST_VIEW_CLASSES):
        return True

    return not viewsets.get_view_attr(view, "request_log", True)


def whitelist(view):
    """
    Exclude a view from request logs and traces.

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
    """
    Logs only request context that OpenTelemetry HTTP instrumentation does not
    capture automatically (authenticated ``user_id`` / ``username``, censored
    query/body, custom correlation headers). Trace context (``otelTraceID`` /
    ``otelSpanID``) is injected by ``opentelemetry-instrumentation-logging``.
    """

    async_capable = True
    sync_capable = False

    def __init__(self, get_response):
        self.get_response = get_response
        if iscoroutinefunction(self.get_response):
            markcoroutinefunction(self)

    async def __call__(self, request):
        if is_whitelisted(request):
            return await self.get_response(request)

        extra = self._extract_audit_info(request)
        response = await self.get_response(request)
        extra["status_code"] = response.status_code
        extra.update(self._extract_user(request))
        if trace_id := _current_trace_id():
            response.headers["X-Trace-ID"] = trace_id
        logger.info("", extra=extra)
        return response

    def process_exception(self, request, exception):
        # Registered by Django via hasattr() in load_middleware; runs for view/render errors.
        if is_whitelisted(request):
            return None
        extra = self._extract_audit_info(request)
        extra.update(self._extract_user(request))
        logger.exception(str(exception), exc_info=exception, extra=extra)
        return None

    def _extract_audit_info(self, request) -> dict[str, Any]:
        extra: dict[str, Any] = {
            "method": request.method,
            "path": request.path,
            "query_params": _censor(request.GET.dict()),
        }
        if correlation := self._extract_headers(request):
            extra["headers"] = correlation

        content_type = request.headers.get("content-type")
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

    def _extract_headers(self, request) -> dict[str, str]:
        headers = request.headers
        return {name: value for name in _CORRELATION_HEADERS if (value := headers.get(name))}

    def _extract_user(self, request) -> dict[str, Any]:
        # Username is unique only among live rows; soft-deleted accounts can reuse it.
        user_id = None
        username = None
        with contextlib.suppress(Exception):
            user = request.user
            if getattr(user, "is_authenticated", False):
                user_id = user.pk
                username = user.username
        return {"user_id": user_id, "username": username}
