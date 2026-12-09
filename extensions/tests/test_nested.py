import uuid

from rest_framework import viewsets

from django.test import SimpleTestCase
from extensions.nested.mixins import NestedViewSetMixin
from extensions.nested.routers import ExtendedDefaultRouter, compose_parent_pk_kwarg_name


class _StubViewSet(viewsets.ViewSet):
    pass


class NestedRouterTests(SimpleTestCase):
    def test_compose_parent_pk_kwarg_name(self):
        self.assertEqual(compose_parent_pk_kwarg_name("group"), "parent_lookup_group")

    def test_nested_register_builds_parent_lookup_in_url(self):
        router = ExtendedDefaultRouter()
        router.register(r"groups", _StubViewSet, basename="group").register(
            r"permissions",
            _StubViewSet,
            basename="group-permissions",
            parents_query_lookups=["group"],
        )
        nested_prefix = router.registry[-1][0]
        self.assertIn("parent_lookup_group", nested_prefix)


class NestedViewSetMixinCoerceTests(SimpleTestCase):
    def test_uid_suffix_casts_valid_uuid(self):
        value = "550e8400-e29b-41d4-a716-446655440000"
        cleaned = NestedViewSetMixin._coerce_parent_lookups({"owner_uid": value})
        self.assertEqual(cleaned["owner_uid"], uuid.UUID(value))

    def test_uid_suffix_falls_back_to_string_when_invalid(self):
        cleaned = NestedViewSetMixin._coerce_parent_lookups({"owner_uid": "SKU-001"})
        self.assertEqual(cleaned["owner_uid"], "SKU-001")

    def test_code_suffix_is_not_forced_to_uuid(self):
        cleaned = NestedViewSetMixin._coerce_parent_lookups({"product_code": "SKU-001"})
        self.assertEqual(cleaned["product_code"], "SKU-001")
