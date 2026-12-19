"""JWT request authentication.

``JWTAuthenticationMiddleware`` authenticates once and sets ``request.user``.
DRF ``JWTAuthentication`` reuses the outcome cached on the Django request.
"""

from extensions.auth.authentication import JWTAuthentication
from extensions.auth.middleware import JWTAuthenticationMiddleware

__all__ = [
    "JWTAuthentication",
    "JWTAuthenticationMiddleware",
]
