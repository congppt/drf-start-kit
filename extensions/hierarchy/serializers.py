from __future__ import annotations

from typing import Any, override

from rest_framework.exceptions import ValidationError

from django.utils.translation import gettext as _
from extensions.serializers.model import ModelSerializer

from .models import HierarchyMixin


class HierarchySerializer(ModelSerializer):
    """Single-row hierarchy serializer: API-layer parent invariants.

    Requires ``Meta.model`` to extend :class:`~extensions.hierarchy.models.HierarchyMixin`.
    Mirrors :meth:`~extensions.hierarchy.models.HierarchyMixin._validate_parent`
    as field errors for the effective ``parent``.

    ``path`` is model-derived — include it on the concrete serializer if the API
    should expose it (typically as read-only).
    """

    def validate_hierarchy(self, attrs: dict[str, Any]) -> dict[str, Any]:
        model = self.Meta.model
        if not issubclass(model, HierarchyMixin):
            raise TypeError(
                f"{type(self).__name__} requires Meta.model to extend HierarchyMixin, "
                f"got {model.__name__}."
            )

        instance = self.instance
        if instance is None:
            return attrs

        # Explicit ``parent: null`` must clear; do not fall back via ``or``.
        parent = attrs["parent"] if "parent" in attrs else instance.parent
        if parent is None or not isinstance(parent, model):
            return attrs

        parent_field_name = next(
            (
                field.field_name
                for field in self._writable_fields
                if field.source == "parent" or field.field_name == "parent"
            ),
            "parent",
        )

        if parent.pk == instance.pk:
            raise ValidationError({parent_field_name: [_("A node cannot be its own parent.")]})
        if instance.path and parent.path.startswith(instance.path):
            raise ValidationError(
                {parent_field_name: [_("A node cannot be moved under its own descendant.")]}
            )
        return attrs

    @override
    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        attrs = super().validate(attrs)
        return self.validate_hierarchy(attrs)
