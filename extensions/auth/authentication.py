"""JWT authentication shared by Django middleware and DRF."""

from __future__ import annotations

from rest_framework_simplejwt.authentication import JWTAuthentication as SimpleJWTAuthentication

_CACHE = "_jwt_authentication"


class JWTAuthentication(SimpleJWTAuthentication):
    """Validate a Bearer token once per request.

    The first ``authenticate()`` call, usually middleware, runs SimpleJWT and
    stores the outcome on the Django request. Later calls reuse that outcome:
    ``(user, token)``, ``None``, or the same auth error.
    """

    def authenticate(self, request):
        django_request = getattr(request, "_request", request)
        if hasattr(django_request, _CACHE):
            cached = getattr(django_request, _CACHE)
            if isinstance(cached, Exception):
                raise cached
            return cached

        try:
            result = super().authenticate(django_request)
        except Exception as exc:
            setattr(django_request, _CACHE, exc)
            raise
        setattr(django_request, _CACHE, result)
        return result
