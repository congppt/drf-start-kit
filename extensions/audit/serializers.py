from extensions.serializers.model import ModelSerializer

SOFT_DELETE_FIELDS = ("is_deleted", "deleted_at", "deleted_by")
AUDIT_FIELDS = ("created_at", "created_by", "updated_at", "updated_by")


class ExcludeDeleteModelSerializer(ModelSerializer):
    """Drop soft-delete columns from the payload."""

    def get_field_names(self, declared_fields, info):
        fields = super().get_field_names(declared_fields, info)
        return [name for name in fields if name not in SOFT_DELETE_FIELDS]


class ExcludeAuditableModelSerializer(ExcludeDeleteModelSerializer):
    """Drop soft-delete and audit stamp columns from the payload."""

    def get_field_names(self, declared_fields, info):
        fields = super().get_field_names(declared_fields, info)
        return [name for name in fields if name not in AUDIT_FIELDS]
