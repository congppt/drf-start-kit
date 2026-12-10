import uuid
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import Group
from django.core.exceptions import ObjectDoesNotExist
from django.test import SimpleTestCase
from extensions.relations import PrimaryKeyRelatedField, SlugRelatedField


class BatchRelationWriteTests(SimpleTestCase):
    def setUp(self):
        self.pk_field = PrimaryKeyRelatedField(queryset=Group.objects.all())
        self.slug_field = SlugRelatedField(slug_field="name", queryset=Group.objects.all())

    def test_pk_bool_is_incorrect_type(self):
        with self.assertRaises(Exception) as ctx:
            self.pk_field.to_internal_value(True)
        self.assertIn("incorrect_type", str(ctx.exception.detail))

    def test_slug_bool_is_invalid(self):
        with patch.object(self.slug_field, "get_queryset") as get_qs:
            get_qs.return_value.get.side_effect = TypeError()
            with self.assertRaises(Exception) as ctx:
                self.slug_field.to_internal_value(True)
        self.assertIn("invalid", str(ctx.exception.detail))

    def test_pk_single_uses_get_like_drf(self):
        uid = uuid.uuid4()
        obj = type("Row", (), {"pk": uid})()
        with patch.object(self.pk_field, "get_queryset") as get_qs:
            qs = get_qs.return_value
            qs.get.return_value = obj
            result = self.pk_field.to_internal_value(uid)
            qs.get.assert_called_once_with(pk=uid)
            qs.filter.assert_not_called()
        self.assertIs(result, obj)


    def test_pk_primed_cache_skips_get(self):
        uid = uuid.uuid4()
        obj = type("Row", (), {"pk": uid})()
        self.pk_field._cache[uid] = obj
        with patch.object(self.pk_field, "get_queryset") as get_qs:
            result = self.pk_field.to_internal_value(uid)
            get_qs.assert_not_called()
        self.assertIs(result, obj)

    def test_pk_missing_uses_pk_value_message(self):
        with patch.object(self.pk_field, "get_queryset") as get_qs:
            get_qs.return_value.get.side_effect = ObjectDoesNotExist()
            with self.assertRaises(Exception) as ctx:
                self.pk_field.to_internal_value(999_999_999)
        self.assertIn("999999999", str(ctx.exception.detail))

    def test_slug_missing_uses_slug_message(self):
        with patch.object(self.slug_field, "get_queryset") as get_qs:
            get_qs.return_value.get.side_effect = ObjectDoesNotExist()
            with self.assertRaises(Exception) as ctx:
                self.slug_field.to_internal_value("no-such-group-name")
        self.assertIn("no-such-group-name", str(ctx.exception.detail))
        self.assertIn("name", str(ctx.exception.detail))

    def test_ambiguous_batch_lookup_fails_validation(self):
        model = MagicMock()
        model._meta.get_field.return_value.unique = True
        model._meta.constraints = []
        a, b = MagicMock(), MagicMock()
        a.name = "dup"
        b.name = "dup"
        field = SlugRelatedField(slug_field="name", queryset=MagicMock(model=model))
        with patch.object(field, "get_queryset") as get_qs:
            get_qs.return_value.model = model
            get_qs.return_value.filter.return_value = [a, b]
            with self.assertRaises(Exception) as ctx:
                field.lookup_many(["dup"])
        self.assertIn("multiple_matches", str(ctx.exception.detail))

    def test_pk_use_pk_only_optimization(self):
        self.assertTrue(self.pk_field.use_pk_only_optimization())