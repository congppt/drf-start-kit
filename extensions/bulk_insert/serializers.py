from __future__ import annotations

from typing import ClassVar, override

from extensions.relations import prime_related_fields
from extensions.serializers import ListSerializer, ModelSerializer

from .helpers import BulkValidateFn, run_bulk_validate


class BulkInsertSerializer(ListSerializer):
    """Shared list serializer for ``many=True`` bulk create.

    Resource code subclasses this and sets ``bulk_validators`` — the child item
    serializer only points ``Meta.list_serializer_class`` here::

        class BulkInsertRowSerializer(BulkInsertSerializer):
            bulk_validators = (validate_duplicate_uniques,)

        class RowSerializer(ModelSerializer):
            class Meta:
                model = Row
                fields = [...]
                list_serializer_class = BulkInsertRowSerializer

    On list write: **prime** relation fields, run ``bulk_validators``, then
    per-item validation.

    ``create`` is ``QuerySet.bulk_create`` for ``ModelSerializer`` children; the
    caller must prepare ``validated_data`` (strip request-only fields, etc.).
    Non-model children fall back to DRF's per-item create.

    Hierarchy batch items live in :mod:`extensions.bulk_insert.hierarchy`.
    """

    bulk_validators: ClassVar[tuple[BulkValidateFn, ...]] = ()

    @override
    def to_internal_value(self, data):
        if isinstance(data, list):
            prime_related_fields(self.child, data)
            for validate in type(self).bulk_validators:
                run_bulk_validate(self.child, data, validate)
        return super().to_internal_value(data)

    @override
    def create(self, validated_data):
        child = self.child
        if not isinstance(child, ModelSerializer):
            return super().create(validated_data)
        model = child.Meta.model
        return model._default_manager.bulk_create([model(**attrs) for attrs in validated_data])
