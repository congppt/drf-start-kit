from __future__ import annotations

from extensions.serializers import CharField, ModelSerializer

from .fields import HierarchyParentField


class HierarchyBulkInsertSerializer(ModelSerializer):
    """Base serializer for hierarchy bulk create payloads.

    Declares request fields normally so subclasses override via the usual DRF
    pattern::

        from extensions.bulk_insert import bulk_insert_serializer
        from extensions.hierarchy import (
            HierarchyBulkInsertSerializer,
            validate_hierarchy_batch,
        )

        class NodeCreateSerializer(HierarchyBulkInsertSerializer):
            class Meta:
                model = Node
                fields = ["virtual_id", "virtual_parent", ...]
                list_serializer_class = bulk_insert_serializer(validate_hierarchy_batch)

    * ``virtual_id`` — temporary PK within the batch
    * ``virtual_parent`` — parent for this item: earlier ``virtual_id`` **or**
      existing PrefixedSequence code / ``pk`` (``source="parent"`` → model FK)
    """

    virtual_id = CharField()
    virtual_parent = HierarchyParentField(
        source="parent",
        virtual_pk_field="virtual_id",
        required=False,
        allow_null=True,
    )
