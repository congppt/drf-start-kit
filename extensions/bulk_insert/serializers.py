from __future__ import annotations

from extensions.relations import prime_related_fields
from extensions.serializers import ListSerializer, ModelSerializer

from .validators import BulkValidateFn, run_bulk_validate


def bulk_insert_serializer(*bulk_validators: BulkValidateFn) -> type[ListSerializer]:
    """Return a list serializer class for ``Meta.list_serializer_class``::

        class NodeCreateSerializer(ModelSerializer):
            class Meta:
                model = Node
                list_serializer_class = bulk_insert_serializer(
                    validate_duplicate_writable_pks,
                    validate_hierarchy_batch,
                )

        NodeCreateSerializer(data=[...], many=True)

    On list write: **prime** relation fields, run ``bulk_validators``, then
    per-row validation. For hierarchy batches the caller should run
    :func:`~extensions.bulk_insert.create.prepare_hierarchy_bulk_rows` on the
    raw list first so in-batch ``parent`` temps are not primed as FKs.

    ``create`` is ``QuerySet.bulk_create`` for ``ModelSerializer`` children; the
    caller must prepare ``validated_data`` (strip request-only fields, resolve
    hierarchy parents, etc.). Non-model children fall back to DRF's per-row create.
    """
    validators = bulk_validators
    if validators:
        suffix = "_".join(getattr(fn, "__name__", "Custom") for fn in validators)
    else:
        suffix = "NoValidate"

    class BulkInsertListSerializer(ListSerializer):
        def to_internal_value(self, data):
            if isinstance(data, list):
                prime_related_fields(self.child, data)
                for validate in validators:
                    run_bulk_validate(self.child, data, validate)
            return super().to_internal_value(data)

        def create(self, validated_data):
            child = self.child
            if not isinstance(child, ModelSerializer):
                return super().create(validated_data)
            model = child.Meta.model
            return model._default_manager.bulk_create([model(**attrs) for attrs in validated_data])

    BulkInsertListSerializer.__name__ = f"BulkInsertList_{suffix}"
    BulkInsertListSerializer.__qualname__ = (
        f"bulk_insert_serializer.<locals>.{BulkInsertListSerializer.__name__}"
    )
    BulkInsertListSerializer.__module__ = __name__
    return BulkInsertListSerializer
