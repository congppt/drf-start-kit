"""Process-wide OpenTelemetry setup for Django HTTP and stdlib logging.

Call ``setup()`` once per process from ``AppConfig.ready``. Gunicorn workers
each import the WSGI app after fork, so the batch exporter thread starts in
the worker.

``service.name`` comes from ``OTEL_SERVICE_NAME`` or ``OTEL_RESOURCE_ATTRIBUTES``.
If neither is set, the SDK uses ``unknown_service``.

Traces export over OTLP when ``OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`` or
``OTEL_EXPORTER_OTLP_ENDPOINT`` is set. The traces variable is signal-specific
and wins; the other is the shared default for traces, metrics, and logs.
Instrumentation still runs without an exporter so request spans and
``X-Trace-ID`` exist locally. ``OTEL_SDK_DISABLED=true`` skips setup.

Log records get ``otelTraceID`` / ``otelSpanID``. Logs stay on the existing
console handler; this module does not attach an OTLP log exporter. Loki
collects those stdout lines (Promtail, Alloy, or a collector filelog
receiver), not via an OTLP traces variable.
"""

from __future__ import annotations

import atexit
import os
from urllib.parse import urlparse


def setup() -> None:
    if os.getenv("OTEL_SDK_DISABLED", "").strip().lower() in {"1", "true", "yes"}:
        return

    from opentelemetry import trace
    from opentelemetry.instrumentation.django import DjangoInstrumentor
    from opentelemetry.instrumentation.logging import LoggingInstrumentor
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create())
    if _otlp_configured():
        provider.add_span_processor(BatchSpanProcessor(_span_exporter()))
    trace.set_tracer_provider(provider)
    atexit.register(provider.shutdown)

    DjangoInstrumentor().instrument(response_hook=_attach_user)
    from opentelemetry.instrumentation.django.middleware.otel_middleware import _DjangoMiddleware

    # Keep OTEL_PYTHON_DJANGO_EXCLUDED_URLS, and also skip the request-log whitelist.
    _DjangoMiddleware._excluded_urls = _TraceExcludes(_DjangoMiddleware._excluded_urls)
    LoggingInstrumentor().instrument(
        inject_trace_context=True,
        set_logging_format=False,
        enable_log_auto_instrumentation=False,
    )


def _otlp_configured() -> bool:
    return bool(os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT") or os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"))


def _span_exporter():
    protocol = os.getenv("OTEL_EXPORTER_OTLP_PROTOCOL", "grpc").strip().lower()
    if protocol in {"http/protobuf", "http"}:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    else:
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
    return OTLPSpanExporter()


class _TraceExcludes:
    """Skip traces for OTEL excluded URLs and for the request-log whitelist."""

    def __init__(self, env_excludes):
        self._env_excludes = env_excludes

    def url_disabled(self, url: str) -> bool:
        if self._env_excludes.url_disabled(url):
            return True
        from extensions.middlewares.log import is_whitelisted_path

        return is_whitelisted_path(urlparse(url).path)


def _attach_user(span, request, _response) -> None:
    # request_hook runs before JWT middleware, so request.user is not set yet.
    # response_hook runs after the middleware stack. JWT middleware always sets user.
    if request.user.is_authenticated and span.is_recording():
        span.set_attribute("user.id", str(request.user.pk))
