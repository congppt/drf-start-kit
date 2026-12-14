from __future__ import annotations

from typing import ClassVar

from extensions.bulk_insert.errors import BulkValidateFn
from extensions.bulk_insert.serializers import BulkInsertSerializer
from extensions.hierarchy import HierarchySerializer
from extensions.serializers import CharField

from .fields import VirtualParentField
from .validators import validate_hierarchy_batch


class BulkInsertHierarchySerializer(BulkInsertSerializer):
    """List serializer for hierarchy bulk create.

    Ships :func:`validate_hierarchy_batch`. Virtual PK collection runs via
    :meth:`VirtualParentField.prepare_bulk_prime` in ``prime_child_fields``.
    """

    bulk_validators: ClassVar[tuple[BulkValidateFn, ...]] = (validate_hierarchy_batch,)


class BatchItemHierarchySerializer(HierarchySerializer):
    """Hierarchy **item** serializer for bulk create payloads (not the list).

    Declares request fields normally so subclasses override via the usual DRF
    pattern::

        from extensions.bulk_insert.hierarchy import (
            BatchItemHierarchySerializer,
            BulkInsertHierarchySerializer,
        )

        class NodeBatchItemSerializer(BatchItemHierarchySerializer):
            class Meta:
                model = Node
                fields = ["virtual_id", "virtual_parent", ...]
                list_serializer_class = BulkInsertHierarchySerializer

    * ``virtual_id`` — temporary PK within the batch
    * ``virtual_parent`` — parent for this item: earlier ``virtual_id`` **or**
      existing PrefixedSequence code / ``pk`` (``source="parent"`` → model FK)

    Batch-only rules live on :class:`BulkInsertHierarchySerializer`.
    Single-row parent invariants come from
    :class:`~extensions.hierarchy.HierarchySerializer`.
    """

    virtual_id = CharField()
    virtual_parent = VirtualParentField(
        source="parent",
        virtual_pk_field="virtual_id",
        required=False,
        allow_null=True,
    )
