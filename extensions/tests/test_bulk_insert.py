import uuid
from unittest.mock import patch

from rest_framework.exceptions import ValidationError

from django.test import SimpleTestCase
from django.test.utils import isolate_apps
from django.db import connection, models

from extensions.bulk_insert import (
    BulkInsertSerializer,
    collect_duplicate_unique_errors,
    validate_duplicate_uniques,
)
from extensions.serializers import CharField, ModelSerializer, Serializer


class _RowSerializer(Serializer):
    name = CharField()

    class Meta:
        list_serializer_class = BulkInsertSerializer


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

    def test_bulk_validators_on_list_subclass(self):
        def reject_all(_child, items):
            if items:
                raise ValidationError([{"name": ["blocked"]}])

        class BulkInsertRowSerializer(BulkInsertSerializer):
            bulk_validators = (reject_all,)

        class RowSerializer(Serializer):
            name = CharField()

            class Meta:
                list_serializer_class = BulkInsertRowSerializer

        ser = RowSerializer(data=[{"name": "a"}], many=True)
        self.assertFalse(ser.is_valid())
        self.assertIn("name", ser.errors[0])

    def test_model_create_uses_bulk_create(self):
        from django.contrib.auth.models import Group

        class GroupSerializer(ModelSerializer):
            class Meta:
                model = Group
                fields = ["name"]
                list_serializer_class = BulkInsertSerializer

        ser = GroupSerializer(many=True)
        with patch.object(Group.objects, "bulk_create", side_effect=lambda objs, **kw: objs) as bulk:
            with patch.object(Group.objects, "create") as create:
                result = ser.create([{"name": "g1"}, {"name": "g2"}])
        create.assert_not_called()
        bulk.assert_called_once()
        self.assertEqual([obj.name for obj in result], ["g1", "g2"])


@isolate_apps("extensions")
class DuplicateUniqueErrorsTests(SimpleTestCase):
    databases = {"default"}

    def setUp(self):
        class Item(models.Model):
            code = models.CharField(max_length=32, unique=True)
            region = models.CharField(max_length=8)
            sku = models.CharField(max_length=32)

            class Meta:
                app_label = "extensions"
                constraints = [
                    models.UniqueConstraint(fields=("region", "sku"), name="uq_item_region_sku"),
                ]

        self.item_model = Item
        with connection.schema_editor() as schema_editor:
            schema_editor.create_model(Item)

    def tearDown(self):
        with connection.schema_editor() as schema_editor:
            schema_editor.delete_model(self.item_model)

    def _serializer(self, *, list_validators=()):
        item_model = self.item_model

        class BulkInsertItemSerializer(BulkInsertSerializer):
            bulk_validators = tuple(list_validators)

        class ItemSerializer(ModelSerializer):
            class Meta:
                model = item_model
                fields = ["code", "region", "sku"]
                list_serializer_class = BulkInsertItemSerializer

        return ItemSerializer

    def test_duplicate_unique_field_in_batch(self):
        child = self._serializer()()
        errors = collect_duplicate_unique_errors(
            child,
            [
                {"code": "A", "region": "n", "sku": "1"},
                {"code": "A", "region": "s", "sku": "2"},
            ],
        )
        self.assertEqual(errors[0]["code"], ["Duplicate value in batch."])
        self.assertEqual(errors[1]["code"], ["Duplicate value in batch."])
        self.assertEqual(errors[0].get("region"), None)

    def test_duplicate_unique_constraint_set_in_batch(self):
        child = self._serializer()()
        errors = collect_duplicate_unique_errors(
            child,
            [
                {"code": "A", "region": "n", "sku": "1"},
                {"code": "B", "region": "n", "sku": "1"},
            ],
        )
        self.assertIn("non_field_errors", errors[0])
        self.assertIn("non_field_errors", errors[1])
        self.assertNotIn("code", errors[0])

    def test_blank_unique_values_are_ignored(self):
        child = self._serializer()()
        errors = collect_duplicate_unique_errors(
            child,
            [
                {"code": "", "region": "n", "sku": "1"},
                {"code": "", "region": "s", "sku": "2"},
            ],
        )
        self.assertEqual(errors, [{}, {}])

    def test_validate_duplicate_uniques_list_shape(self):
        ser = self._serializer(list_validators=(validate_duplicate_uniques,))(
            data=[
                {"code": "A", "region": "n", "sku": "1"},
                {"code": "A", "region": "s", "sku": "2"},
            ],
            many=True,
        )
        self.assertFalse(ser.is_valid())
        self.assertIsInstance(ser.errors, list)
        self.assertIn("code", ser.errors[0])
        self.assertIn("code", ser.errors[1])

    def test_collect_duplicate_unique_errors_requires_model_serializer(self):
        class PlainSerializer(Serializer):
            name = CharField()

        with self.assertRaises(TypeError):
            collect_duplicate_unique_errors(PlainSerializer(), [{"name": "a"}])

    def test_duplicate_unique_field_against_database(self):
        self.item_model.objects.create(code="A", region="n", sku="1")
        child = self._serializer()()
        errors = collect_duplicate_unique_errors(
            child,
            [{"code": "A", "region": "s", "sku": "2"}],
        )
        self.assertEqual(errors[0]["code"], ["This field must be unique."])

    def test_duplicate_unique_constraint_against_database(self):
        self.item_model.objects.create(code="A", region="n", sku="1")
        child = self._serializer()()
        errors = collect_duplicate_unique_errors(
            child,
            [{"code": "B", "region": "n", "sku": "1"}],
        )
        self.assertEqual(
            errors[0]["non_field_errors"],
            ["The fields region, sku must make a unique set."],
        )

    def test_unique_constraints_from_mti_parent(self):
        class Place(models.Model):
            name = models.CharField(max_length=50)
            city = models.CharField(max_length=50)
            code = models.CharField(max_length=32, unique=True)

            class Meta:
                app_label = "extensions"
                constraints = [
                    models.UniqueConstraint(fields=("name", "city"), name="uq_place_name_city"),
                ]

        class Restaurant(Place):
            menu = models.CharField(max_length=50)

            class Meta:
                app_label = "extensions"

        with connection.schema_editor() as schema_editor:
            schema_editor.create_model(Place)
            schema_editor.create_model(Restaurant)
        try:

            class RestaurantSerializer(ModelSerializer):
                class Meta:
                    model = Restaurant
                    fields = ["name", "city", "code", "menu"]

            child = RestaurantSerializer()
            errors = collect_duplicate_unique_errors(
                child,
                [
                    {"name": "a", "city": "x", "code": "1", "menu": "m1"},
                    {"name": "a", "city": "x", "code": "2", "menu": "m2"},
                ],
            )
            self.assertIn("non_field_errors", errors[0])
            self.assertIn("non_field_errors", errors[1])

            errors = collect_duplicate_unique_errors(
                child,
                [
                    {"name": "a", "city": "x", "code": "1", "menu": "m1"},
                    {"name": "b", "city": "y", "code": "1", "menu": "m2"},
                ],
            )
            self.assertEqual(errors[0]["code"], ["Duplicate value in batch."])
            self.assertEqual(errors[1]["code"], ["Duplicate value in batch."])
        finally:
            with connection.schema_editor() as schema_editor:
                schema_editor.delete_model(Restaurant)
                schema_editor.delete_model(Place)
