"""
Bind ``request.user`` into audit actor context for the request.

Runs after whatever middleware sets ``request.user``: JWT middleware in this
kit, or Django's ``AuthenticationMiddleware`` for session auth. Auth does not
import this module.
"""

from __future__ import annotations

from asgiref.sync import iscoroutinefunction, markcoroutinefunction
from django.core.exceptions import ImproperlyConfigured

from .context import bind_actor


class AuditActorMiddleware:
    async_capable = True
    sync_capable = False

    def __init__(self, get_response):
        self.get_response = get_response
        if iscoroutinefunction(self.get_response):
            markcoroutinefunction(self)

    async def __call__(self, request):
        if not hasattr(request, "user"):
            raise ImproperlyConfigured(
                "AuditActorMiddleware requires request.user to be set by an earlier "
                "authentication middleware."
            )
        user = request.user
        if user.is_authenticated:
            with bind_actor(user):
                return await self.get_response(request)
        return await self.get_response(request)
