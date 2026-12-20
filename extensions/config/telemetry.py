"""Process-wide OpenTelemetry setup for Django HTTP and stdlib logging.

Call ``config()`` once per process from ``AppConfig.ready``. Gunicorn workers
each import the WSGI app after fork, so exporter threads start in the worker.
Each process gets its own ``service.instance.id``, so worker metrics stay
separate series in Prometheus.

``service.name`` comes from ``OTEL_SERVICE_NAME`` or ``OTEL_RESOURCE_ATTRIBUTES``.
If neither is set, the SDK uses ``unknown_service``.

Traces and metrics export over OTLP when the matching endpoint is set:
``OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`` / ``OTEL_EXPORTER_OTLP_METRICS_ENDPOINT``,
or the shared ``OTEL_EXPORTER_OTLP_ENDPOINT``. The signal-specific variable wins.
Point that endpoint at the collector, not at Tempo or Prometheus.

Instrumentation still runs without an exporter, so request spans, HTTP metrics,
and ``X-Trace-ID`` exist locally. ``OTEL_SDK_DISABLED=true`` skips setup.

Log records get ``otelTraceID`` / ``otelSpanID``. Logs stay on the console
handler. This module does not attach an OTLP log exporter.
"""

from __future__ import annotations

import atexit
import os
from urllib.parse import urlparse


def config() -> None:
    if _sdk_disabled():
        return

    from opentelemetry.sdk.resources import Resource

    resource = Resource.create()
    _configure_tracing(resource)
    _configure_metrics(resource)
    _instrument_django()
    _instrument_logging()


def _sdk_disabled() -> bool:
    return os.getenv("OTEL_SDK_DISABLED", "").strip().lower() in {"1", "true", "yes"}


def _configure_tracing(resource) -> None:
    from opentelemetry import trace
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=resource)
    if _otlp_configured("TRACES"):
        provider.add_span_processor(BatchSpanProcessor(_span_exporter()))
    trace.set_tracer_provider(provider)
    atexit.register(provider.shutdown)


def _configure_metrics(resource) -> None:
    from opentelemetry import metrics
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader

    readers = []
    if _otlp_configured("METRICS"):
        readers.append(PeriodicExportingMetricReader(_metric_exporter()))
    provider = MeterProvider(resource=resource, metric_readers=readers)
    metrics.set_meter_provider(provider)
    atexit.register(provider.shutdown)


def _instrument_django() -> None:
    from opentelemetry.instrumentation.django import DjangoInstrumentor
    from opentelemetry.instrumentation.django.middleware.otel_middleware import _DjangoMiddleware

    DjangoInstrumentor().instrument(response_hook=_attach_user)
    # Keep OTEL_PYTHON_DJANGO_EXCLUDED_URLS, and also skip the request-log whitelist.
    _DjangoMiddleware._excluded_urls = _ExcludeList(_DjangoMiddleware._excluded_urls)


def _instrument_logging() -> None:
    from opentelemetry.instrumentation.logging import LoggingInstrumentor

    LoggingInstrumentor().instrument(
        inject_trace_context=True,
        set_logging_format=False,
        enable_log_auto_instrumentation=False,
    )


def _otlp_configured(signal: str) -> bool:
    return bool(os.getenv(f"OTEL_EXPORTER_OTLP_{signal}_ENDPOINT") or os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"))


def _otlp_http() -> bool:
    return os.getenv("OTEL_EXPORTER_OTLP_PROTOCOL", "grpc").strip().lower() in {"http/protobuf", "http"}


def _span_exporter():
    if _otlp_http():
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    else:
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
    return OTLPSpanExporter()


def _metric_exporter():
    if _otlp_http():
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
    else:
        from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
    return OTLPMetricExporter()


class _ExcludeList:
    """Skip traces and HTTP metrics for OTEL excluded URLs and the request-log whitelist."""

    def __init__(self, env_excludes):
        self._env_excludes = env_excludes

    def url_disabled(self, url: str) -> bool:
        if self._env_excludes.url_disabled(url):
            return True
        from extensions.middlewares.log import is_whitelisted_path

        return is_whitelisted_path(urlparse(url).path)


def _attach_user(span, request, _response) -> None:
    if request.user.is_authenticated and span.is_recording():
        span.set_attribute("user.id", str(request.user.pk))
