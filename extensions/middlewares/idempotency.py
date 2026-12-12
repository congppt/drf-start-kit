from __future__ import annotations

from typing import Any

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.urls import Resolver404, resolve
from rest_framework.permissions import SAFE_METHODS

from extensions import viewsets
from extensions.cache import cache, hash_digest, join_key

_SUPPORTED_BACKENDS = frozenset(
    {
        "django.core.cache.backends.redis.RedisCache",
        "django.core.cache.backends.memcached.PyMemcacheCache",
        "django.core.cache.backends.memcached.PyLibMCCache",
    }
)

_STATE_STARTED = "started"
_STATE_COMPLETE = "complete"
_MAX_KEY_LENGTH = 255


class IdempotencyMiddleware:
    """
    Replay unsafe requests that send the same ``Idempotency-Key``.

    Opt in with ``idempotency_ttl`` on an APIView / ViewSet:

    - ``idempotency_ttl = 3600`` — every unsafe action on that view
    - ``idempotency_ttl = {"create": 3600, "update": 600}`` — per DRF action name

    Endpoints without a matching TTL ignore the header.

    Concurrent duplicates while the first request is in flight receive ``409``
    (no shared Future). After completion, matching retries replay the stored
    response with ``X-Idempotent-Replayed: true``.
    """

    def __init__(self, get_response):
        """Fail fast when ``CACHES['default']`` cannot atomically ``add`` (SET NX)."""
        self._assert_supported_cache(settings.CACHES["default"]["BACKEND"])
        self.get_response = get_response

    def __call__(self, request: HttpRequest):
        """
        Claim → dispatch → store, or short-circuit with a cached / error response.

        On view exceptions the claim key is deleted so the client may retry.
        """
        prepared = self._prepare(request)
        if prepared is None:
            return self.get_response(request)
        if isinstance(prepared, HttpResponse):
            return prepared

        cache_key, fingerprint, ttl = prepared
        try:
            response = self.get_response(request)
        except Exception:
            cache.delete(cache_key)
            raise
        return self._finalize(cache_key, fingerprint, response, ttl)

    def _prepare(self, request: HttpRequest) -> tuple[str, str, int] | HttpResponse | None:
        """
        Return ``(cache_key, fingerprint, ttl)`` when this request owns the claim,
        an ``HttpResponse`` to return immediately, or ``None`` to pass through.

        Uses Django cache ``add`` (SET NX / Memcached add) as the atomic claim.
        Relies on DRF ``SAFE_METHODS`` so GET/HEAD/OPTIONS never claim.
        """
        if request.method in SAFE_METHODS:
            return None

        ttl = self._ttl_for_request(request)
        if ttl is None:
            return None

        raw_key = request.headers.get("idempotency-key")
        if raw_key is None:
            return None

        idempotency_key = raw_key.strip()
        if not idempotency_key or len(idempotency_key) > _MAX_KEY_LENGTH:
            return self._json_error(
                f"Idempotency key must be 1-{_MAX_KEY_LENGTH} characters.",
                status=400,
            )

        fingerprint = self._fingerprint(request)
        cache_key = self._cache_key(
            scope=self._scope(request),
            method=request.method,
            path=request.path,
            idempotency_key=idempotency_key,
        )

        if cache.add(cache_key, self._started_payload(fingerprint), timeout=ttl):
            return cache_key, fingerprint, ttl

        existing = cache.get(cache_key)
        if not isinstance(existing, dict):
            return self._json_error("Idempotency key is already in progress.", status=409)

        if existing.get("fingerprint") != fingerprint:
            return self._json_error(
                "Idempotency key was used with a different request payload.",
                status=422,
            )

        if existing.get("state") == _STATE_COMPLETE:
            return self._replay_response(existing)
        return self._json_error("Idempotency key is already in progress.", status=409)

    def _ttl_for_request(self, request: HttpRequest) -> int | None:
        """
        Resolve opt-in TTL for this route, or ``None`` to ignore the header.

        Uses Django ``resolve(path_info)`` → ``ResolverMatch.func`` (the
        ``as_view()`` callable). TTL is read via ``viewsets.get_view_attr``,
        which follows DRF wiring order: ``view.initkwargs`` (from
        ``ViewSet.as_view(..., idempotency_ttl=…)`` / ``@action`` kwargs) →
        ``view.cls`` / ``view.view_class`` → attribute on the callable.

        When the value is a ``dict``, the action name comes from
        ``view.actions`` — the HTTP-method → action map that
        ``rest_framework.viewsets.ViewSet.as_view`` attaches to the view
        function (e.g. ``{"post": "create", "put": "update"}``). Missing
        action or non-int entry means not opted in.
        """
        try:
            match = resolve(request.path_info)
        except (Resolver404, ImproperlyConfigured):
            return None

        raw = viewsets.get_view_attr(match.func, "idempotency_ttl", None)
        if raw is None or isinstance(raw, int):
            return raw
        if not isinstance(raw, dict):
            return None

        actions = getattr(match.func, "actions", None)
        if not isinstance(actions, dict):
            return None
        action = actions.get(request.method.lower())
        if action is None:
            return None
        ttl = raw.get(action)
        return ttl if isinstance(ttl, int) else None

    def _json_error(self, detail: str, *, status: int) -> JsonResponse:
        """DRF-shaped ``{"detail": ...}`` error body without entering the view."""
        return JsonResponse({"detail": detail}, status=status)

    def _fingerprint(self, request: HttpRequest) -> str:
        """
        Hash of method + path + raw query + raw body.

        Uses ``META['QUERY_STRING']`` (unparsed) rather than ``request.GET`` so
        key order and repeated keys stay faithful to the wire format.
        ``request.body`` may cache the stream; fine for idempotent unsafe
        methods that already buffer the body for parsers.
        """
        return hash_digest(
            b"\0".join(
                [
                    request.method.encode("utf-8"),
                    request.path.encode("utf-8"),
                    request.META.get("QUERY_STRING", "").encode("utf-8"),
                    request.body,
                ]
            )
        )

    def _scope(self, request: HttpRequest) -> str:
        """
        Partition keys by caller so clients cannot collide on the same key.

        Prefer ``Authorization`` (hashed); otherwise first ``X-Forwarded-For``
        hop or ``REMOTE_ADDR``. Header access mirrors LoggingMiddleware
        (``request.headers``).
        """
        auth = request.headers.get("authorization")
        if auth:
            return join_key("auth", hash_digest(auth, n=32))
        forwarded = request.headers.get("x-forwarded-for")
        ip = forwarded.split(",")[0].strip() if forwarded else request.META.get("REMOTE_ADDR") or "unknown"
        return join_key("anon", hash_digest(ip, n=32))

    def _cache_key(self, *, scope: str, method: str, path: str, idempotency_key: str) -> str:
        """
        Stable Redis/Memcached key: scope + method + hashed path + hashed key.

        Path is hashed so long/unicode routes stay within backend key limits
        without changing equality semantics.
        """
        return join_key(
            "idempotency",
            scope,
            method,
            hash_digest(path, n=32),
            hash_digest(idempotency_key),
        )

    def _started_payload(self, fingerprint: str) -> dict[str, Any]:
        """In-flight claim marker stored by ``cache.add``."""
        return {"state": _STATE_STARTED, "fingerprint": fingerprint}

    def _replay_response(self, payload: dict[str, Any]) -> HttpResponse:
        """Rebuild the completed response and mark it as a replay."""
        response = HttpResponse(
            content=payload["content"],
            status=int(payload["status"]),
            content_type=payload.get("content_type") or None,
        )
        response["X-Idempotent-Replayed"] = "true"
        return response

    def _finalize(
        self, cache_key: str, fingerprint: str, response: HttpResponse, ttl: int
    ) -> HttpResponse:
        """
        Persist a successful response, or drop the claim on 5xx / streaming.

        Streaming responses expose Django's ``HttpResponseBase.streaming`` and
        cannot be buffered safely for replay.
        """
        if response.status_code >= 500:
            cache.delete(cache_key)
            return response

        payload = self._complete_payload(fingerprint, response)
        if payload is None:
            cache.delete(cache_key)
            return response

        cache.set(cache_key, payload, timeout=ttl)
        return response

    def _complete_payload(self, fingerprint: str, response: HttpResponse) -> dict[str, Any] | None:
        """Serialize a bufferable response for later replay, or ``None`` to skip."""
        if getattr(response, "streaming", False):
            return None
        return {
            "state": _STATE_COMPLETE,
            "fingerprint": fingerprint,
            "status": response.status_code,
            "content": response.content,
            "content_type": response.headers.get("Content-Type", ""),
        }

    @staticmethod
    def _assert_supported_cache(backend: str) -> None:
        """Raise ``ImproperlyConfigured`` unless the backend supports atomic add."""
        if backend not in _SUPPORTED_BACKENDS:
            raise ImproperlyConfigured(
                "IdempotencyMiddleware requires CACHES['default']['BACKEND'] in "
                f"{sorted(_SUPPORTED_BACKENDS)}; got {backend!r}"
            )
