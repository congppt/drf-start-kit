from __future__ import annotations

from typing import override

from extensions.relations import prime_related_fields
from extensions.serializers import ListSerializer, ModelSerializer

from .helpers import BulkValidateFn, run_bulk_validate


def bulk_insert_serializer(*bulk_validators: BulkValidateFn) -> type[ListSerializer]:
    """Return a list serializer class for ``Meta.list_serializer_class``::

        class RowCreateSerializer(ModelSerializer):
            class Meta:
                model = Row
                fields = [...]
                list_serializer_class = bulk_insert_serializer(validate_duplicate_uniques)

        RowCreateSerializer(data=[...], many=True)

    On list write: **prime** relation fields, run ``bulk_validators``, then
    per-item validation.

    ``create`` is ``QuerySet.bulk_create`` for ``ModelSerializer`` children; the
    caller must prepare ``validated_data`` (strip request-only fields, etc.).
    Non-model children fall back to DRF's per-item create.

    Hierarchy bulk create lives in :mod:`extensions.hierarchy`.
    """
    validators = bulk_validators
    if validators:
        prefix = "_".join(getattr(fn, "__name__", "Custom") for fn in validators)
    else:
        prefix = "NoValidate"

    class BulkInsertListSerializer(ListSerializer):
        @override
        def to_internal_value(self, data):
            if isinstance(data, list):
                prime_related_fields(self.child, data)
                for validate in validators:
                    run_bulk_validate(self.child, data, validate)
            return super().to_internal_value(data)

        @override
        def create(self, validated_data):
            child = self.child
            if not isinstance(child, ModelSerializer):
                return super().create(validated_data)
            model = child.Meta.model
            return model._default_manager.bulk_create([model(**attrs) for attrs in validated_data])

    BulkInsertListSerializer.__name__ = f"{prefix}BulkInsertList"
    BulkInsertListSerializer.__qualname__ = (
        f"bulk_insert_serializer.<locals>.{BulkInsertListSerializer.__name__}"
    )
    BulkInsertListSerializer.__module__ = __name__
    return BulkInsertListSerializer
