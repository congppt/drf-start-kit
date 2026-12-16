from extensions import mixins


class CreateAuditableModelMixin(mixins.CreateModelMixin):
    def perform_create(self, serializer):
        serializer.save(performed_by=self.request.user)


class UpdateAuditableModelMixin(mixins.UpdateModelMixin):
    def perform_update(self, serializer):
        serializer.save(performed_by=self.request.user)


class DestroyAuditableModelMixin(mixins.DestroyModelMixin):
    def perform_destroy(self, instance):
        instance.delete(performed_by=self.request.user)
