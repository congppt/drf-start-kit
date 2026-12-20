from __future__ import annotations

from typing import ClassVar, override

from rest_framework.fields import CharField

from extensions.bulk_insert.errors import BulkValidateFn
from extensions.bulk_insert.serializers import BulkInsertSerializer
from extensions.bulk_insert.values import none_if_blank, normalize_bulk_key
from extensions.hierarchy.serializers import HierarchySerializer
from extensions.relations import ManyRelatedField
from extensions.serializers.model import ModelSerializer

from .fields import VirtualParentField
from .validators import validate_hierarchy_batch


class BulkInsertHierarchySerializer(BulkInsertSerializer):
    """List serializer for hierarchy bulk create.

    Ships :func:`validate_hierarchy_batch` and collects in-batch virtual PKs
    before relation priming.

    **In-batch parent contract** (enforced by
    :func:`~extensions.bulk_insert.hierarchy.validators.validate_hierarchy_batch`,
    consumed here): when ``virtual_parent`` names another row's ``virtual_id``,
    that parent row **must appear earlier in the payload**. ``create`` walks
    ``validated_data`` in order, maps ``virtual_id →`` instance, and resolves
    string parents from that map — it does not topo-sort. A forward reference
    reaching ``create`` is a validator bug.

    Per row: drop request-only virtual PKs, resolve in-batch parents, call
    :meth:`~extensions.hierarchy.models.HierarchyMixin.set_parent` (``pk`` already
    assigned in ``__init__``; empty ``path`` ⇒ no descendant rewrite), then one
    ``bulk_create`` — no per-row ``save``.
    """

    bulk_validators: ClassVar[tuple[BulkValidateFn, ...]] = (validate_hierarchy_batch,)

    @override
    def prime_child_fields(self, items) -> None:
        for field in self.child._writable_fields:
            relation = field.child_relation if isinstance(field, ManyRelatedField) else field
            if isinstance(relation, VirtualParentField):
                relation.collect_virtual_pks(items)
        super().prime_child_fields(items)

    @override
    def create(self, validated_data):
        # Relies on validate_hierarchy_batch: in-batch virtual parents refer only to
        # earlier rows, so a single forward pass can resolve them. No topo-sort here.
        child = self.child
        if not isinstance(child, ModelSerializer):
            return super().create(validated_data)

        model = child.Meta.model
        parent_field = next(
            (
                field
                for field in child._writable_fields
                if isinstance(field, VirtualParentField)
            ),
            None,
        )
        if parent_field is None:
            raise TypeError(
                f"{type(self).__name__} requires a VirtualParentField on the child serializer."
            )

        virtual_pk_field = parent_field.virtual_pk_field
        parent_source = parent_field.source
        created_by_virtual: dict[str, object] = {}
        instances = []
        for attrs in validated_data:
            attrs = dict(attrs)
            virtual_raw = none_if_blank(attrs.pop(virtual_pk_field, None))
            parent_val = attrs.pop(parent_source, None)
            if parent_val is not None and not isinstance(parent_val, model):
                # String left by VirtualParentField = in-batch virtual_id (earlier row).
                parent_val = created_by_virtual[normalize_bulk_key(parent_val)]
            instance = model(**attrs)
            # pk from the model default (or payload); earlier set_parent calls filled parent.path.
            instance.set_parent(parent_val)
            if virtual_raw is not None:
                created_by_virtual[normalize_bulk_key(virtual_raw)] = instance
            instances.append(instance)
        return model._default_manager.bulk_create(instances)


class BatchItemHierarchySerializer(HierarchySerializer):
    """Hierarchy **item** serializer for bulk create payloads (not the list).

    Declares request fields normally so subclasses override via the usual DRF
    pattern::

        from extensions.serializers import (
            BatchItemHierarchySerializer,
            BulkInsertHierarchySerializer,
        )

        class NodeBatchItemSerializer(BatchItemHierarchySerializer):
            class Meta:
                model = Node
                fields = ["virtual_id", "virtual_parent", ...]
                list_serializer_class = BulkInsertHierarchySerializer

    * ``virtual_id`` — temporary PK within the batch
    * ``virtual_parent`` — parent for this item: an **earlier** row's ``virtual_id``
      **or** an existing PrefixedSequence code / ``pk`` (``source="parent"`` → model FK).
      Parent-after-child in the same payload is rejected by
      :func:`~extensions.bulk_insert.hierarchy.validators.validate_hierarchy_batch`;
      :class:`BulkInsertHierarchySerializer` create assumes that order.

    Batch-only rules live on :class:`BulkInsertHierarchySerializer`.
    Single-row parent invariants come from
    :class:`~extensions.serializers.HierarchySerializer`.
    """

    virtual_id = CharField()
    virtual_parent = VirtualParentField(
        source="parent",
        virtual_pk_field="virtual_id",
        required=False,
        allow_null=True,
    )
