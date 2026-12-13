import uuid
from unittest.mock import patch

from django.db import connection
from django.test import SimpleTestCase
from django.test.utils import isolate_apps

from extensions.bulk_insert import bulk_insert_serializer
from extensions.hierarchy import (
    HierarchyBulkInsertSerializer,
    HierarchyMixin,
    HierarchyParentField,
    collect_hierarchy_batch_errors,
    parent_lookup_field,
    validate_hierarchy_batch,
)
from extensions.serializers import CharField, Serializer
from extensions.sequence import PrefixedSequenceField, SequenceField


@isolate_apps("extensions")
class HierarchyBulkInsertTests(SimpleTestCase):
    databases = {"default"}

    def setUp(self):
        class Node(HierarchyMixin):
            class Meta:
                app_label = "extensions"

        self.node_model = Node
        with connection.schema_editor() as schema_editor:
            schema_editor.create_model(Node)

    def tearDown(self):
        with connection.schema_editor() as schema_editor:
            schema_editor.delete_model(self.node_model)

    def _serializer(self):
        node_model = self.node_model

        class NodeSerializer(HierarchyBulkInsertSerializer):
            class Meta:
                model = node_model
                fields = ["virtual_id", "virtual_parent"]
                list_serializer_class = bulk_insert_serializer(validate_hierarchy_batch)

        return NodeSerializer

    def test_base_uses_hierarchy_parent_field(self):
        ser = self._serializer()()
        self.assertIsInstance(ser.fields["virtual_parent"], HierarchyParentField)
        self.assertEqual(ser.fields["virtual_parent"].source, "parent")
        self.assertEqual(ser.fields["virtual_parent"].slug_field, "pk")

    def test_parent_lookup_prefers_prefixed_sequence(self):
        class CodedNode(HierarchyMixin):
            seq = SequenceField()
            code = PrefixedSequenceField(prefix="TC-", min_width=4, sequence_field="seq")

            class Meta:
                app_label = "extensions"

        self.assertEqual(parent_lookup_field(CodedNode, "parent"), "code")
        self.assertEqual(parent_lookup_field(self.node_model, "parent"), "pk")

        class CodedSerializer(HierarchyBulkInsertSerializer):
            class Meta:
                model = CodedNode
                fields = ["virtual_id", "virtual_parent"]

        self.assertEqual(CodedSerializer().fields["virtual_parent"].slug_field, "code")

    def test_requires_virtual_pk_field(self):
        with self.assertRaises(TypeError):
            HierarchyParentField(source="parent")

    def test_rejects_explicit_slug_field(self):
        with self.assertRaises(AssertionError):
            HierarchyParentField(
                source="parent", virtual_pk_field="virtual_id", slug_field="code"
            )

    def test_rejects_explicit_queryset(self):
        with self.assertRaises(AssertionError):
            HierarchyParentField(
                source="parent",
                virtual_pk_field="virtual_id",
                queryset=self.node_model.objects.all(),
            )

    def test_non_mapping_item_flagged(self):
        from rest_framework.settings import api_settings

        errors = collect_hierarchy_batch_errors(
            self._serializer()(),
            [{"virtual_id": "root", "virtual_parent": None}, "bad"],
        )
        self.assertEqual(errors[0], {})
        self.assertIn(api_settings.NON_FIELD_ERRORS_KEY, errors[1])

    def test_self_parent_rejected(self):
        items = [{"virtual_id": "n1", "virtual_parent": "n1"}]
        errors = collect_hierarchy_batch_errors(self._serializer()(), items)
        self.assertIn("virtual_parent", errors[0])

    def test_forward_parent_virtual_id_rejected(self):
        items = [
            {"virtual_id": "child", "virtual_parent": "root"},
            {"virtual_id": "root", "virtual_parent": None},
        ]
        errors = collect_hierarchy_batch_errors(self._serializer()(), items)
        self.assertEqual(
            errors[0]["virtual_parent"],
            ["Parent must appear before its children in the batch."],
        )
        self.assertEqual(errors[1], {})

    def test_mutual_forward_parent_rejected(self):
        items = [
            {"virtual_id": "a", "virtual_parent": "b"},
            {"virtual_id": "b", "virtual_parent": "a"},
        ]
        errors = collect_hierarchy_batch_errors(self._serializer()(), items)
        self.assertEqual(
            errors[0]["virtual_parent"],
            ["Parent must appear before its children in the batch."],
        )
        self.assertEqual(errors[1], {})

    def test_duplicate_virtual_id_rejected(self):
        errors = collect_hierarchy_batch_errors(
            self._serializer()(),
            [
                {"virtual_id": "a", "virtual_parent": None},
                {"virtual_id": "a", "virtual_parent": None},
            ],
        )
        self.assertIn("virtual_id", errors[0])
        self.assertIn("virtual_id", errors[1])

    def test_prefixed_sequence_prefix_rejected(self):
        with patch(
            "extensions.hierarchy.validators._prefixed_sequence_prefixes",
            return_value=("TC-",),
        ):
            errors = collect_hierarchy_batch_errors(
                self._serializer()(),
                [{"virtual_id": "TC-0001", "virtual_parent": None}],
            )
        self.assertIn("virtual_id", errors[0])

    def test_existing_db_parent_accepted(self):
        parent = self.node_model(path="")
        parent.save()
        errors = collect_hierarchy_batch_errors(
            self._serializer()(),
            [
                {"virtual_id": "root", "virtual_parent": str(parent.pk)},
                {"virtual_id": "child", "virtual_parent": "root"},
            ],
        )
        self.assertEqual(errors, [{}, {}])

    def test_hierarchy_parent_field_resolves_db_parent(self):
        parent = self.node_model(path="")
        parent.save()
        field = self._serializer()().fields["virtual_parent"]
        field.prime([str(parent.pk)])
        self.assertEqual(field.to_internal_value(str(parent.pk)).pk, parent.pk)

    def test_hierarchy_parent_field_keeps_virtual_id_string(self):
        parent = self.node_model(path="")
        parent.save()
        field = self._serializer()().fields["virtual_parent"]
        items = [
            {"virtual_id": "root", "virtual_parent": str(parent.pk)},
            {"virtual_id": "child", "virtual_parent": "root"},
        ]
        field.prime_items(items, field_name="virtual_parent")
        self.assertEqual(field.to_internal_value("root"), "root")
        self.assertEqual(field.to_internal_value(str(parent.pk)).pk, parent.pk)
        self.assertIn(str(parent.pk), field._cache)
        self.assertNotIn("root", field._cache)

    def test_missing_db_parent_rejected(self):
        missing = str(uuid.uuid7())
        errors = collect_hierarchy_batch_errors(
            self._serializer()(),
            [{"virtual_id": "root", "virtual_parent": missing}],
        )
        self.assertEqual(
            errors[0]["virtual_parent"],
            [f'Invalid pk "{missing}" - object does not exist.'],
        )

    def test_collect_hierarchy_batch_errors_requires_model_serializer(self):
        class PlainSerializer(Serializer):
            name = CharField()

        with self.assertRaises(TypeError):
            collect_hierarchy_batch_errors(PlainSerializer(), [])
