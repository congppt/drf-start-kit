from rest_framework.permissions import (
    AllowAny,
    DjangoModelPermissions,
    IsAdminUser,
    IsAuthenticated,
    IsAuthenticatedOrReadOnly,
)

from extensions.choice.permissions import ChoiceModelPermissions

from .factory import permissions_class
from .django_strict import StrictDjangoModelPermissions

__all__ = [
    "AllowAny",
    "ChoiceModelPermissions",
    "DjangoModelPermissions",
    "IsAdminUser",
    "IsAuthenticated",
    "IsAuthenticatedOrReadOnly",
    "permissions_class",
    "StrictDjangoModelPermissions",
]