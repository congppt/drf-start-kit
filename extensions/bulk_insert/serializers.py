from __future__ import annotations

from collections.abc import Mapping
from typing import ClassVar, Protocol, override, runtime_checkable

from extensions.relations import BatchRelatedMixin, ManyRelatedField
from extensions.serializers import ListSerializer, ModelSerializer

from .errors import BulkValidateFn, run_bulk_validate


@runtime_checkable
class SupportsBulkPrimePrep(Protocol):
    """Field that must scan bulk rows before column extract + :meth:`prime`."""

    def prepare_bulk_prime(self, items: list) -> None: ...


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

    On list write: run ``bulk_validators``, **prime** relation fields, then
    per-item validation.

    ``create`` is ``QuerySet.bulk_create`` for ``ModelSerializer`` children; the
    caller must prepare ``validated_data`` (strip request-only fields, etc.).
    Non-model children fall back to DRF's per-item create.

    Hierarchy batch items live in :mod:`extensions.bulk_insert.hierarchy`.
    """

    bulk_validators: ClassVar[tuple[BulkValidateFn, ...]] = ()

    def prime_child_fields(self, items) -> None:
        """Optional prep, then collect each batched relation column → :meth:`~extensions.relations.BatchRelatedMixin.prime`."""
        if not isinstance(items, list):
            return
        for field in self.child._writable_fields:
            many = isinstance(field, ManyRelatedField)
            relation = field.child_relation if many else field
            if not isinstance(relation, BatchRelatedMixin):
                continue
            if isinstance(relation, SupportsBulkPrimePrep):
                relation.prepare_bulk_prime(items)
            name = field.field_name
            values = []
            for item in items:
                if not isinstance(item, Mapping):
                    raise TypeError(
                        f"prime_child_fields expects mapping items, got {type(item).__name__}."
                    )
                value = item.get(name)
                if value is None:
                    continue
                if not many:
                    values.append(value)
                elif isinstance(value, list):
                    values.extend(value)
            relation.prime(values)

    @override
    def to_internal_value(self, data):
        if isinstance(data, list):
            for validate in type(self).bulk_validators:
                run_bulk_validate(self.child, data, validate)
            self.prime_child_fields(data)
        return super().to_internal_value(data)

    @override
    def create(self, validated_data):
        child = self.child
        if not isinstance(child, ModelSerializer):
            return super().create(validated_data)
        model = child.Meta.model
        return model._default_manager.bulk_create([model(**attrs) for attrs in validated_data])
