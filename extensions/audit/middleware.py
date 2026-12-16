"""
Bind ``request.user`` into audit actor context for the request.

Runs after auth middleware that sets ``request.user``
(``JWTAuthenticationMiddleware``). Auth does not import this module.
"""

from __future__ import annotations

from asgiref.sync import iscoroutinefunction, markcoroutinefunction

from .context import bind_actor


class AuditActorMiddleware:
    async_capable = True
    sync_capable = False

    def __init__(self, get_response):
        self.get_response = get_response
        if iscoroutinefunction(self.get_response):
            markcoroutinefunction(self)

    async def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and getattr(user, "is_authenticated", False):
            with bind_actor(user):
                return await self.get_response(request)
        return await self.get_response(request)
