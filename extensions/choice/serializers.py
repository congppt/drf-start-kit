from uuid import UUID

from rest_framework import serializers

from django.db import models


class BaseChoiceSerializer(serializers.Serializer):
    value = serializers.SerializerMethodField()
    label = serializers.SerializerMethodField()
    color = serializers.CharField(default=None)

    def get_value(self, obj) -> int | str | UUID:
        if isinstance(obj, models.Model):
            return obj.pk
        return obj

    def get_label(self, obj) -> str:
        label = getattr(obj, "label", None)
        if label is not None:
            return label
        return str(obj)


class ChoiceSerializer(BaseChoiceSerializer):
    group = serializers.CharField(default=None)
    default = serializers.BooleanField(default=False)
    clearable = serializers.BooleanField(default=True)
