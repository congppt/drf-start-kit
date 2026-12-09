from rest_framework.routers import DefaultRouter, SimpleRouter

from extensions.nested.routers import ExtendedDefaultRouter, ExtendedSimpleRouter

__all__ = [
    "DefaultRouter",
    "ExtendedDefaultRouter",
    "ExtendedSimpleRouter",
    "SimpleRouter",
]