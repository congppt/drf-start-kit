from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.http import HttpResponse, StreamingHttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from extensions.cache import cache
from extensions.middlewares.idempotency import IdempotencyMiddleware, _SUPPORTED_BACKENDS

_LOCMEM = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "idempotency-tests",
    }
}


def _with_ttl(view, ttl=60):
    view.idempotency_ttl = ttl
    return view


@override_settings(CACHES=_LOCMEM)
class IdempotencyMiddlewareTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.factory = RequestFactory()
        self.supported = frozenset({"django.core.cache.backends.locmem.LocMemCache"})

    def _middleware(self, get_response):
        match = type("Match", (), {"func": get_response})()
        resolve_patcher = patch(
            "extensions.middlewares.idempotency.resolve",
            return_value=match,
        )
        resolve_patcher.start()
        self.addCleanup(resolve_patcher.stop)
        with patch(
            "extensions.middlewares.idempotency._SUPPORTED_BACKENDS",
            self.supported,
        ):
            return IdempotencyMiddleware(get_response)

    def test_init_rejects_unsupported_backend(self):
        with self.assertRaises(ImproperlyConfigured):
            IdempotencyMiddleware._assert_supported_cache(
                "django.core.cache.backends.dummy.DummyCache"
            )
        for backend in _SUPPORTED_BACKENDS:
            IdempotencyMiddleware._assert_supported_cache(backend)

    def test_missing_ttl_ignores_header(self):
        calls = {"n": 0}

        def view(request):
            calls["n"] += 1
            return HttpResponse(b"ok", status=200)

        mw = self._middleware(view)
        headers = {"HTTP_IDEMPOTENCY_KEY": "k1", "HTTP_AUTHORIZATION": "Bearer aaa"}
        body = b"{}"
        mw(self.factory.post("/api/items/", data=body, content_type="application/json", **headers))
        mw(self.factory.post("/api/items/", data=body, content_type="application/json", **headers))
        self.assertEqual(calls["n"], 2)

    def test_missing_header_passes_through(self):
        response = HttpResponse(b"ok", status=200)
        mw = self._middleware(_with_ttl(lambda request: response))
        request = self.factory.post("/api/items/", data=b"{}", content_type="application/json")
        self.assertIs(mw(request), response)

    def test_get_passes_through_even_with_header(self):
        response = HttpResponse(b"ok", status=200)
        mw = self._middleware(_with_ttl(lambda request: response))
        request = self.factory.get("/api/items/", HTTP_IDEMPOTENCY_KEY="k1")
        self.assertIs(mw(request), response)

    def test_empty_key_is_bad_request(self):
        mw = self._middleware(_with_ttl(lambda request: HttpResponse(b"ok")))
        request = self.factory.post(
            "/api/items/", data=b"{}", content_type="application/json", HTTP_IDEMPOTENCY_KEY="  "
        )
        response = mw(request)
        self.assertEqual(response.status_code, 400)

    def test_first_request_cached_second_replayed(self):
        calls = {"n": 0}

        def view(request):
            calls["n"] += 1
            return HttpResponse(b'{"id":1}', status=201, content_type="application/json")

        mw = self._middleware(_with_ttl(view, 60))
        headers = {"HTTP_IDEMPOTENCY_KEY": "create-1", "HTTP_AUTHORIZATION": "Bearer aaa"}
        body = b'{"name":"a"}'
        first = mw(self.factory.post("/api/items/", data=body, content_type="application/json", **headers))
        second = mw(self.factory.post("/api/items/", data=body, content_type="application/json", **headers))

        self.assertEqual(first.status_code, 201)
        self.assertNotIn("X-Idempotent-Replayed", first)
        self.assertEqual(second.status_code, 201)
        self.assertEqual(second.content, first.content)
        self.assertEqual(second["X-Idempotent-Replayed"], "true")
        self.assertEqual(calls["n"], 1)

    def test_same_key_different_body_conflicts(self):
        mw = self._middleware(_with_ttl(lambda request: HttpResponse(b"ok", status=200)))
        headers = {"HTTP_IDEMPOTENCY_KEY": "create-1", "HTTP_AUTHORIZATION": "Bearer aaa"}
        mw(self.factory.post("/api/items/", data=b'{"a":1}', content_type="application/json", **headers))
        response = mw(
            self.factory.post("/api/items/", data=b'{"a":2}', content_type="application/json", **headers)
        )
        self.assertEqual(response.status_code, 422)

    def test_in_progress_returns_conflict(self):
        mw = self._middleware(_with_ttl(lambda request: HttpResponse(b"ok", status=200)))
        request = self.factory.post(
            "/api/items/",
            data=b"{}",
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY="k-progress",
            HTTP_AUTHORIZATION="Bearer aaa",
        )
        key = mw._cache_key(
            scope=mw._scope(request),
            method="POST",
            path="/api/items/",
            idempotency_key="k-progress",
        )
        cache.add(key, {"state": "started", "fingerprint": mw._fingerprint(request)}, timeout=60)
        response = mw(request)
        self.assertEqual(response.status_code, 409)

    def test_server_error_releases_key(self):
        calls = {"n": 0}

        def view(request):
            calls["n"] += 1
            return HttpResponse(b"err", status=503)

        mw = self._middleware(_with_ttl(view))
        headers = {"HTTP_IDEMPOTENCY_KEY": "k-5xx", "HTTP_AUTHORIZATION": "Bearer aaa"}
        body = b"{}"
        first = mw(self.factory.post("/api/items/", data=body, content_type="application/json", **headers))
        second = mw(self.factory.post("/api/items/", data=body, content_type="application/json", **headers))
        self.assertEqual(first.status_code, 503)
        self.assertEqual(second.status_code, 503)
        self.assertEqual(calls["n"], 2)

    def test_exception_releases_key(self):
        calls = {"n": 0}

        def view(request):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("boom")
            return HttpResponse(b"ok", status=200)

        mw = self._middleware(_with_ttl(view))
        headers = {"HTTP_IDEMPOTENCY_KEY": "k-exc", "HTTP_AUTHORIZATION": "Bearer aaa"}
        body = b"{}"
        with self.assertRaises(RuntimeError):
            mw(self.factory.post("/api/items/", data=body, content_type="application/json", **headers))
        response = mw(self.factory.post("/api/items/", data=body, content_type="application/json", **headers))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(calls["n"], 2)

    def test_streaming_response_not_cached(self):
        calls = {"n": 0}

        def view(request):
            calls["n"] += 1
            return StreamingHttpResponse(iter([b"x"]), status=200)

        mw = self._middleware(_with_ttl(view))
        headers = {"HTTP_IDEMPOTENCY_KEY": "k-stream", "HTTP_AUTHORIZATION": "Bearer aaa"}
        mw(self.factory.post("/api/items/", data=b"{}", content_type="application/json", **headers))
        mw(self.factory.post("/api/items/", data=b"{}", content_type="application/json", **headers))
        self.assertEqual(calls["n"], 2)

    def test_scopes_by_authorization(self):
        calls = {"n": 0}

        def view(request):
            calls["n"] += 1
            return HttpResponse(b"ok", status=200)

        mw = self._middleware(_with_ttl(view))
        body = b"{}"
        mw(
            self.factory.post(
                "/api/items/",
                data=body,
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY="same",
                HTTP_AUTHORIZATION="Bearer one",
            )
        )
        mw(
            self.factory.post(
                "/api/items/",
                data=body,
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY="same",
                HTTP_AUTHORIZATION="Bearer two",
            )
        )
        self.assertEqual(calls["n"], 2)

    def test_action_initkwargs_overrides_class_ttl(self):
        from extensions import viewsets

        class ViewSet:
            idempotency_ttl = 60

        def callback(request):
            return HttpResponse(b"ok")

        callback.cls = ViewSet
        callback.initkwargs = {"idempotency_ttl": 600}
        self.assertEqual(viewsets.get_view_attr(callback, "idempotency_ttl"), 600)

    def test_action_ttl_map_applies_matching_action(self):
        calls = {"n": 0}

        def view(request):
            calls["n"] += 1
            return HttpResponse(b"ok", status=201)

        view.idempotency_ttl = {"create": 60, "update": 120}
        view.actions = {"post": "create", "put": "update"}
        mw = self._middleware(view)
        headers = {"HTTP_IDEMPOTENCY_KEY": "map-1", "HTTP_AUTHORIZATION": "Bearer aaa"}
        body = b"{}"
        first = mw(self.factory.post("/api/items/", data=body, content_type="application/json", **headers))
        second = mw(self.factory.post("/api/items/", data=body, content_type="application/json", **headers))
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second["X-Idempotent-Replayed"], "true")
        self.assertEqual(calls["n"], 1)

    def test_action_ttl_map_missing_action_ignores_header(self):
        calls = {"n": 0}

        def view(request):
            calls["n"] += 1
            return HttpResponse(b"ok", status=200)

        view.idempotency_ttl = {"create": 60}
        view.actions = {"post": "create", "put": "update"}
        mw = self._middleware(view)
        headers = {"HTTP_IDEMPOTENCY_KEY": "map-2", "HTTP_AUTHORIZATION": "Bearer aaa"}
        body = b"{}"
        mw(self.factory.put("/api/items/1/", data=body, content_type="application/json", **headers))
        mw(self.factory.put("/api/items/1/", data=body, content_type="application/json", **headers))
        self.assertEqual(calls["n"], 2)

    def test_resolve_uses_initkwargs_ttl(self):
        calls = {"n": 0}

        class ViewSet:
            idempotency_ttl = 60

        def callback(request):
            calls["n"] += 1
            return HttpResponse(b"ok", status=200)

        callback.cls = ViewSet
        callback.initkwargs = {"idempotency_ttl": 120}

        mw = self._middleware(callback)
        headers = {"HTTP_IDEMPOTENCY_KEY": "k-init", "HTTP_AUTHORIZATION": "Bearer aaa"}
        body = b"{}"
        mw(self.factory.post("/api/items/", data=body, content_type="application/json", **headers))
        mw(self.factory.post("/api/items/", data=body, content_type="application/json", **headers))
        self.assertEqual(calls["n"], 1)
