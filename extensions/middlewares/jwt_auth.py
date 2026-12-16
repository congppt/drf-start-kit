"""
JWT authentication middleware — replacement for Django's AuthenticationMiddleware.

Resolves the Bearer access token onto ``request.user`` (or ``AnonymousUser``)
before the view runs. Does not know about audit or other business contexts.
"""

from __future__ import annotations

import contextlib

from asgiref.sync import iscoroutinefunction, markcoroutinefunction, sync_to_async
from django.contrib.auth.models import AnonymousUser
from rest_framework_simplejwt.authentication import JWTAuthentication


class JWTAuthenticationMiddleware:
    async_capable = True
    sync_capable = False

    def __init__(self, get_response):
        self.get_response = get_response
        self._authenticator = JWTAuthentication()
        if iscoroutinefunction(self.get_response):
            markcoroutinefunction(self)

    async def __call__(self, request):
        request.user = await sync_to_async(self._authenticate, thread_sensitive=True)(request)
        return await self.get_response(request)

    def _authenticate(self, request):
        with contextlib.suppress(Exception):
            header = self._authenticator.get_header(request)
            if header is None:
                return AnonymousUser()
            raw_token = self._authenticator.get_raw_token(header)
            if raw_token is None:
                return AnonymousUser()
            validated = self._authenticator.get_validated_token(raw_token)
            return self._authenticator.get_user(validated)
        return AnonymousUser()
