"""JWT authentication shared by Django middleware and DRF."""

from __future__ import annotations

from django.utils.translation import gettext_lazy as _
from rest_framework_simplejwt.authentication import JWTAuthentication as SimpleJWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed
from rest_framework_simplejwt.settings import api_settings

_CACHE = "_jwt_authentication"


class JWTAuthentication(SimpleJWTAuthentication):
    """Validate a Bearer token once per request.

    The first ``authenticate()`` call, usually middleware, runs SimpleJWT and
    stores the outcome on the Django request. Later calls reuse that outcome:
    ``(user, token)``, ``None``, or the same auth error.

    ``USER_AUTHENTICATION_RULE`` is applied here as well as on login/refresh, so
    revoking a user (inactive account or inactive department) invalidates
    already-issued access tokens instead of waiting for them to expire.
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

    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if not api_settings.USER_AUTHENTICATION_RULE(user):
            raise AuthenticationFailed(_("User cannot authenticate."), code="user_not_allowed")
        return user
