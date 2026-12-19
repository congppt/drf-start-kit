"""Set ``request.user`` from the Bearer token before the view runs.

Replacement for Django's AuthenticationMiddleware. Audit and request logging
read ``request.user``; they do not authenticate. Invalid tokens become
``AnonymousUser`` here and are raised later by DRF authentication.
"""

from __future__ import annotations

from asgiref.sync import iscoroutinefunction, markcoroutinefunction, sync_to_async
from django.contrib.auth.models import AnonymousUser

from extensions.auth.authentication import JWTAuthentication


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
        try:
            result = self._authenticator.authenticate(request)
        except Exception:
            return AnonymousUser()
        if result is None:
            return AnonymousUser()
        return result[0]
