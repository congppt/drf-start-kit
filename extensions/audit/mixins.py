from rest_framework.mixins import CreateModelMixin, DestroyModelMixin, UpdateModelMixin


class CreateAuditableModelMixin(CreateModelMixin):
    def perform_create(self, serializer):


class UpdateAuditableModelMixin(UpdateModelMixin):
    def perform_update(self, serializer):


class DestroyAuditableModelMixin(DestroyModelMixin):
    def perform_destroy(self, instance):
