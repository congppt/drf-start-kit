from rest_framework.viewsets import ModelViewSet

from .mixins import (
    CreateAuditableModelMixin,
    DestroyAuditableModelMixin,
    UpdateAuditableModelMixin,
)


class AuditableModelViewSet(
    CreateAuditableModelMixin,
    UpdateAuditableModelMixin,
    DestroyAuditableModelMixin,
    ModelViewSet,
):
    pass
