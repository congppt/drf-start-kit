from typing import override

from rest_framework.serializers import ModelSerializer as _ModelSerializer
from rest_framework.utils.field_mapping import get_nested_relation_kwargs

from ..relations import PrimaryKeyRelatedField, SlugRelatedField


class ModelSerializer(_ModelSerializer):
    serializer_related_field = PrimaryKeyRelatedField
    serializer_related_to_field = SlugRelatedField

    @override
    def build_nested_field(self, field_name, relation_info, nested_depth):
        class NestedSerializer(ModelSerializer):
            class Meta:
                model = relation_info.related_model
                depth = nested_depth - 1
                fields = "__all__"

        return NestedSerializer, get_nested_relation_kwargs(relation_info)