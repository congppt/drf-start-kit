from rest_framework.viewsets import GenericViewSet, ModelViewSet, ReadOnlyModelViewSet

from .utils import get_view_attr

__all__ = [
    "GenericViewSet",
    "ModelViewSet",
    "ReadOnlyModelViewSet",
    "get_view_attr",
]
