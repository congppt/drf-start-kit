from rest_framework.permissions import (
    AllowAny,
    DjangoModelPermissions,
    IsAdminUser,
    IsAuthenticated,
    IsAuthenticatedOrReadOnly,
)

from extensions.choice.permissions import ChoiceModelPermissions

from .django_strict import StrictDjangoModelPermissions
from .factory import permissions_class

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
