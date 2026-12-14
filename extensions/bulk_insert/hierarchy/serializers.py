from __future__ import annotations

from extensions.hierarchy import HierarchySerializer
from extensions.serializers import CharField

from .fields import VirtualParentField


class BatchItemHierarchySerializer(HierarchySerializer):
    """Hierarchy **item** serializer for bulk create payloads (not the list).

    Declares request fields normally so subclasses override via the usual DRF
    pattern::

        from extensions.bulk_insert import BulkInsertSerializer
        from extensions.bulk_insert.hierarchy import (
            BatchItemHierarchySerializer,
            validate_hierarchy_batch,
        )

        class BulkInsertNodeSerializer(BulkInsertSerializer):
            bulk_validators = (validate_hierarchy_batch,)

        class NodeBatchItemSerializer(BatchItemHierarchySerializer):
            class Meta:
                model = Node
                fields = ["virtual_id", "virtual_parent", ...]
                list_serializer_class = BulkInsertNodeSerializer

    * ``virtual_id`` — temporary PK within the batch
    * ``virtual_parent`` — parent for this item: earlier ``virtual_id`` **or**
      existing PrefixedSequence code / ``pk`` (``source="parent"`` → model FK)

    Batch-only rules live on the ``BulkInsert*`` list serializer's
    ``bulk_validators``. Single-row parent invariants come from
    :class:`~extensions.hierarchy.HierarchySerializer`.
    """

    virtual_id = CharField()
    virtual_parent = VirtualParentField(
        source="parent",
        virtual_pk_field="virtual_id",
        required=False,
        allow_null=True,
    )
