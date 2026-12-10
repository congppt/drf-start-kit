import uuid
from unittest.mock import patch

from rest_framework.exceptions import ValidationError

from django.test import SimpleTestCase
from django.test.utils import isolate_apps
from extensions.bulk_insert import (
    bulk_insert_serializer,
    collect_hierarchy_batch_errors,
    create_hierarchy_batch,
    hierarchy_topo_codes,
    prepare_hierarchy_bulk_rows,
    validate_hierarchy_batch,
)
from extensions.bulk_insert.create import hierarchy_batch_parent_map
from extensions.models.hierachy import HierarchyMixin
from extensions.sequence import PrefixedSequenceField, SequenceField
from extensions.serializers import CharField, ModelSerializer, Serializer


class _RowSerializer(Serializer):
    name = CharField()

    class Meta:
        list_serializer_class = bulk_insert_serializer()


class BulkInsertSerializerTests(SimpleTestCase):
    def test_many_true_uses_meta_list_serializer(self):
        ser = _RowSerializer(data=[{"name": "a"}], many=True)
        self.assertIs(type(ser), _RowSerializer.Meta.list_serializer_class)
        self.assertTrue(ser.is_valid(), ser.errors)
        self.assertEqual(len(ser.validated_data), 1)

    def test_primes_before_per_row_validation(self):
        from extensions.serializers import ListSerializer

        ser = _RowSerializer(data=[{"name": "a"}], many=True)
        with patch("extensions.bulk_insert.serializers.prime_related_fields") as prime:
            with patch.object(ListSerializer, "to_internal_value", return_value=[]):
                ser.to_internal_value([{"name": "a"}])
        prime.assert_called_once_with(ser.child, [{"name": "a"}])

    def test_bulk_validators_argument(self):
        def reject_all(_child, rows):
            if rows:
                raise ValidationError({0: {"name": ["blocked"]}})

        class RowSerializer(Serializer):
            name = CharField()

            class Meta:
                list_serializer_class = bulk_insert_serializer(reject_all)

        ser = RowSerializer(data=[{"name": "a"}], many=True)
        self.assertFalse(ser.is_valid())
        self.assertIn("name", ser.errors[0])

    def test_model_create_uses_bulk_create(self):
        from django.contrib.auth.models import Group

        class GroupSerializer(ModelSerializer):
            class Meta:
                model = Group
                fields = ["name"]
                list_serializer_class = bulk_insert_serializer()

        ser = GroupSerializer(many=True)
        with patch.object(Group.objects, "bulk_create", side_effect=lambda objs, **kw: objs) as bulk:
            with patch.object(Group.objects, "create") as create:
                result = ser.create([{"name": "g1"}, {"name": "g2"}])
        create.assert_not_called()
        bulk.assert_called_once()
        self.assertEqual([obj.name for obj in result], ["g1", "g2"])


class HierarchyCreateHelperTests(SimpleTestCase):
    def test_prepare_stashes_in_batch_parent(self):
        external = str(uuid.uuid7())
        rows = [
            {"temp_code": "root", "parent": external},
            {"temp_code": "child", "parent": "root"},
        ]
        prepare_hierarchy_bulk_rows(rows)
        self.assertEqual(rows[0]["parent"], external)
        self.assertNotIn("parent_temp_code", rows[0])
        self.assertIsNone(rows[1]["parent"])
        self.assertEqual(rows[1]["parent_temp_code"], "root")

    def test_topo_parent_before_child(self):
        items = [
            {"temp_code": "c", "parent_temp_code": "b"},
            {"temp_code": "a", "parent": None},
            {"temp_code": "b", "parent_temp_code": "a"},
        ]
        parent_map = hierarchy_batch_parent_map(items)
        self.assertEqual(hierarchy_topo_codes(parent_map), ["a", "b", "c"])

    def test_create_hierarchy_batch_resolves_parents_and_keeps_input_order(self):
        validated = [
            {"temp_code": "child", "parent": None, "parent_temp_code": "root", "name": "c"},
            {"temp_code": "root", "parent": None, "name": "r"},
        ]
        created_names: list[str] = []

        def create_one(attrs):
            parent = attrs.get("parent")
            obj = type("Obj", (), {"pk": attrs["name"], "parent": parent, "name": attrs["name"]})()
            created_names.append(attrs["name"])
            return obj

        result = create_hierarchy_batch(create_one, validated)
        self.assertEqual(created_names, ["r", "c"])  # topo: root then child
        self.assertEqual([obj.name for obj in result], ["c", "r"])  # input order
        self.assertEqual(result[0].parent.name, "r")
        self.assertIsNone(result[1].parent)


@isolate_apps("extensions")
class HierarchyBulkInsertTests(SimpleTestCase):
    def setUp(self):
        class Node(HierarchyMixin):
            seq = SequenceField()
            code = PrefixedSequenceField(prefix="TC-", min_width=4, sequence_field="seq")

            class Meta:
                app_label = "extensions"

        self.node_model = Node

    def _serializer(self):
        node_model = self.node_model

        class NodeSerializer(ModelSerializer):
            temp_code = CharField()
            parent_temp_code = CharField(required=False, allow_null=True, write_only=True)

            class Meta:
                model = node_model
                fields = ["temp_code", "parent", "parent_temp_code"]
                list_serializer_class = bulk_insert_serializer(validate_hierarchy_batch)

        return NodeSerializer

    def test_self_parent_rejected(self):
        rows = [{"temp_code": "n1", "parent": "n1"}]
        prepare_hierarchy_bulk_rows(rows)
        ser = self._serializer()(data=rows, many=True)
        self.assertFalse(ser.is_valid())
        self.assertIn("parent", ser.errors[0])

    def test_cycle_in_batch_rejected(self):
        rows = [{"temp_code": "a", "parent": "b"}, {"temp_code": "b", "parent": "a"}]
        prepare_hierarchy_bulk_rows(rows)
        ser = self._serializer()(data=rows, many=True)
        self.assertFalse(ser.is_valid())
        self.assertIn("parent", ser.errors[0])
        self.assertIn("parent", ser.errors[1])

    def test_duplicate_temp_code_rejected(self):
        ser = self._serializer()(
            data=[{"temp_code": "a", "parent": None}, {"temp_code": "a", "parent": None}],
            many=True,
        )
        self.assertFalse(ser.is_valid())
        self.assertIn("temp_code", ser.errors[0])
        self.assertIn("temp_code", ser.errors[1])

    def test_prefixed_sequence_prefix_rejected(self):
        ser = self._serializer()(data=[{"temp_code": "TC-0001", "parent": None}], many=True)
        self.assertFalse(ser.is_valid())
        self.assertIn("temp_code", ser.errors[0])

    def test_external_parent_skips_batch_cycle_edge(self):
        child = self._serializer()()
        external = str(uuid.uuid7())
        errors = collect_hierarchy_batch_errors(
            child,
            [
                {"temp_code": "root", "parent": external},
                {"temp_code": "child", "parent": "root"},
            ],
        )
        self.assertEqual(errors, {})
