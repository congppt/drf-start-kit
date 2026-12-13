from __future__ import annotations

from typing import Any, override

from rest_framework.exceptions import ValidationError

from django.core.exceptions import ObjectDoesNotExist
from django.db.models import ForeignKey
from django.utils.encoding import smart_str
from django.utils.translation import gettext_lazy as _
from extensions.bulk_insert.helpers import normalize_bulk_key
from extensions.relations import LookupCoercionError, SlugRelatedField
from extensions.sequence import PrefixedSequenceField


def parent_lookup_field(model, parent_fk_name: str) -> str:
    """ORM lookup column for external hierarchy parents.

    Prefers the sole :class:`~extensions.sequence.PrefixedSequenceField` on
    ``model`` (end-user code). If the model has none, uses ``pk``. More than one
    PrefixedSequenceField is ambiguous.

    ``parent_fk_name`` must name a ``ForeignKey`` on ``model`` (validated here so
    bind fails early on misconfiguration).
    """
    fk = model._meta.get_field(parent_fk_name)
    if not isinstance(fk, ForeignKey):
        raise TypeError(
            f"{model.__name__}.{parent_fk_name} must be a ForeignKey, got {type(fk).__name__}."
        )
    prefixed = [
        field
        for field in model._meta.get_fields()
        if isinstance(field, PrefixedSequenceField)
    ]
    if len(prefixed) > 1:
        names = ", ".join(field.name for field in prefixed)
        raise TypeError(
            f"{model.__name__} has multiple PrefixedSequenceField columns ({names}); "
            "HierarchyParentField needs exactly one to resolve external parents."
        )
    if len(prefixed) == 1:
        return prefixed[0].name
    return "pk"


class HierarchyParentField(SlugRelatedField):
    """Single parent input: in-batch virtual PK **or** existing parent code/pk.

    ``parent`` on :class:`~extensions.hierarchy.models.HierarchyMixin` is
    ``ForeignKey("self")``, so the queryset is always the serializer
    ``Meta.model`` (no ``queryset=`` argument). Request name is typically
    ``virtual_parent``. Pass ``source="parent"`` when the request key differs
    from the model FK name.

    ``virtual_pk_field`` is the request key holding the item's temporary batch PK
    (e.g. ``"virtual_id"`` on :class:`HierarchyBulkInsertSerializer`).

    * Value equal to another item's virtual PK → returned as normalized string
      (caller resolves to an instance at create time).
    * Otherwise → model instance looked up by the model's sole
      :class:`~extensions.sequence.PrefixedSequenceField` when present (user-facing
      code), else by ``pk``.

    Empty string is accepted as null (RelatedField coerces ``""`` → ``None``).
    """

    default_error_messages = {
        **getattr(SlugRelatedField, "default_error_messages", {}),
        "incorrect_type": _("Incorrect type. Expected a string or primary key, got {data_type}."),
        "does_not_exist": _('Invalid pk "{pk_value}" - object does not exist.'),
        "does_not_exist_slug": _("Object with {slug_name}={value} does not exist."),
        "multiple_matches": _("Multiple objects match {slug_name}={value}."),
    }

    def __init__(
        self,
        *,
        virtual_pk_field: str,
        **kwargs,
    ):
        self.virtual_pk_field = virtual_pk_field
        self._batch_virtual_pks: set[str] = set()
        kwargs.setdefault("allow_null", True)
        kwargs.setdefault("required", False)
        # ``slug_field`` / ``queryset`` come from Meta.model in :meth:`bind`.
        assert "slug_field" not in kwargs, (
            f"{type(self).__name__} does not accept slug_field=; "
            "it prefers PrefixedSequenceField on the model, else pk."
        )
        assert "queryset" not in kwargs, (
            f"{type(self).__name__} does not accept queryset=; "
            "it uses Meta.model (self-FK). Override get_queryset to filter."
        )
        # Placeholder until bind; SlugRelatedField requires slug_field at init.
        kwargs["slug_field"] = "pk"
        super().__init__(**kwargs)

    @override
    def bind(self, field_name, parent):
        super().bind(field_name, parent)
        model = getattr(getattr(parent, "Meta", None), "model", None)
        if model is None:
            raise TypeError(
                f"{type(self).__name__} requires a ModelSerializer parent with Meta.model."
            )
        self.slug_field = parent_lookup_field(model, self.source)

    @override
    def get_queryset(self):
        model = getattr(getattr(self.parent, "Meta", None), "model", None)
        if model is None:
            raise TypeError(
                f"{type(self).__name__} requires a ModelSerializer parent with Meta.model."
            )
        return model._default_manager.all()

    def _uses_pk_lookup(self) -> bool:
        return self.slug_field == "pk"

    def _key_from_value(self, value):
        """Model-like → slug via ``_instance_key``; otherwise normalize the scalar."""
        if hasattr(value, "pk"):
            return self._instance_key(value)
        return normalize_bulk_key(value)

    @override
    def _coerce_batch_key(self, value):
        if isinstance(value, bool):
            raise LookupCoercionError("incorrect_type", data_type=type(value).__name__)
        try:
            return self._key_from_value(value)
        except Exception as exc:
            raise LookupCoercionError("incorrect_type", data_type=type(value).__name__) from exc

    @override
    def _instance_key(self, obj):
        return normalize_bulk_key(super()._instance_key(obj))

    def _fail_missing(self, raw_value) -> None:
        if self._uses_pk_lookup():
            self.fail("does_not_exist", pk_value=smart_str(raw_value))
        self.fail(
            "does_not_exist_slug",
            slug_name=self.slug_field,
            value=smart_str(raw_value),
        )

    @override
    def _fail_missing_batch(self, absent_keys: list, raw_by_key: dict) -> None:
        if len(absent_keys) == 1:
            self._fail_missing(raw_by_key[absent_keys[0]])
        joined = ", ".join(dict.fromkeys(smart_str(raw_by_key[key]) for key in absent_keys))
        self._fail_missing(joined)

    @override
    def to_internal_value(self, data):
        if data is None:
            if self.allow_null:
                return None
            self.fail("null")
        try:
            key = self._coerce_batch_key(data)
        except LookupCoercionError as exc:
            self.fail(exc.code, **exc.params)
        if key in self._batch_virtual_pks:
            return key
        if key in self._cache:
            obj = self._cache[key]
            if obj is None:
                self._fail_missing_batch([key], {key: data})
            if obj is self._AMBIGUOUS:
                self.fail(
                    "multiple_matches",
                    slug_name=self.lookup_field,
                    value=smart_str(data),
                )
            return obj
        queryset = self.get_queryset()
        try:
            return queryset.get(**{self.slug_field: data})
        except ObjectDoesNotExist:
            self._fail_missing(data)
        except (TypeError, ValueError, ValidationError):
            self.fail("incorrect_type", data_type=type(data).__name__)

    @override
    def to_representation(self, value):
        if value is None:
            return None
        return self._key_from_value(value)

    def prime_items(self, items: list, *, field_name: str | None = None) -> None:
        """Collect batch virtual PKs and prime only external parent values."""
        from extensions.bulk_insert.helpers import (
            empty_bulk_errors,
            flag_non_mapping_item_errors,
            none_if_blank,
            raise_bulk_errors,
        )

        name = field_name or self.field_name
        if not name:
            raise TypeError(f"{type(self).__name__}.prime_items requires a bound field_name.")

        errors = empty_bulk_errors(items)
        flag_non_mapping_item_errors(items, errors)
        raise_bulk_errors(errors)

        virtual_pks: set[str] = set()
        parent_values: list[Any] = []
        for item in items:
            raw = none_if_blank(item.get(self.virtual_pk_field))
            if raw is not None:
                virtual_pks.add(normalize_bulk_key(raw))
            value = none_if_blank(item.get(name))
            if value is not None:
                parent_values.append(value)

        self._batch_virtual_pks = virtual_pks
        values = [value for value in parent_values if normalize_bulk_key(value) not in virtual_pks]
        if values:
            self.prime(values)
