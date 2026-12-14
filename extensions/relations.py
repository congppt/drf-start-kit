from collections import defaultdict
from collections.abc import Iterable, Mapping
from operator import attrgetter
from typing import override

from rest_framework.exceptions import ValidationError
from rest_framework.relations import MANY_RELATION_KWARGS
from rest_framework.relations import ManyRelatedField as _ManyRelatedField
from rest_framework.relations import PrimaryKeyRelatedField as _PrimaryKeyRelatedField
from rest_framework.relations import SlugRelatedField as _SlugRelatedField

from django.utils.encoding import smart_str
from django.utils.translation import gettext_lazy as _


class LookupCoercionError(Exception):
    """Raised from ``_coerce_batch_key`` so ``prime`` can skip bad values."""

    __slots__ = ("code", "params")

    def __init__(self, code: str, **params):
        self.code = code
        self.params = params


class BatchRelatedMixin:
    """Batch `filter(__in=…)` writes; lookups are cached on the field for the serializer lifetime."""

    default_error_messages = {
        "multiple_matches": _("Multiple objects match {slug_name}={value}."),
    }

    def __init__(self, *args, **kwargs):
        kwargs.pop("cached", None)  # always on; accepted for older call sites only
        self._cache: dict = {}
        super().__init__(*args, **kwargs)

    @property
    def lookup_field(self) -> str:
        """ORM lookup path for batch ``__in`` (``slug_field`` on slug fields, else ``pk``)."""
        return getattr(self, "slug_field", "pk")

    @classmethod
    def many_init(cls, *args, **kwargs):
        list_kwargs = {"child_relation": cls(*args, **kwargs)}
        list_kwargs.update({key: value for key, value in kwargs.items() if key in MANY_RELATION_KWARGS})
        return ManyRelatedField(**list_kwargs)

    def lookup_many(self, data: list) -> list:
        keys: list = []
        raw_by_key: dict = {}
        for value in data:
            try:
                key = self._coerce_batch_key(value)
            except LookupCoercionError as exc:
                self.fail(exc.code, **exc.params)
            keys.append(key)
            raw_by_key.setdefault(key, value)
        found = self._fetch(keys)
        absent_keys = [key for key in keys if found.get(key) is None]
        if absent_keys:
            self._fail_missing_batch(absent_keys, raw_by_key)
        ambiguous = [key for key in keys if found.get(key) is self._AMBIGUOUS]
        if ambiguous:
            self.fail(
                "multiple_matches",
                slug_name=self.lookup_field,
                value=smart_str(raw_by_key[ambiguous[0]]),
            )
        return [found[key] for key in keys]

    def prime(self, values: Iterable):
        keys = []
        for value in values:
            try:
                keys.append(self._coerce_batch_key(value))
            except LookupCoercionError:
                continue
        if keys:
            self._fetch(keys)

    def to_internal_value(self, data):
        """Use prime / batch _cache when present; otherwise DRF get()."""
        try:
            key = self._coerce_batch_key(data)
        except LookupCoercionError as exc:
            self.fail(exc.code, **exc.params)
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
        return super().to_internal_value(data)

    _AMBIGUOUS = object()

    def _coerce_batch_key(self, value):
        raise NotImplementedError

    def _instance_key(self, obj):
        if hasattr(self, "slug_field"):
            slug = self.slug_field
            if "__" in slug:
                slug = slug.replace("__", ".")
            return attrgetter(slug)(obj)
        return obj.pk

    def _fail_missing_batch(self, absent_keys: list, raw_by_key: dict) -> None:
        if hasattr(self, "slug_field"):
            if len(absent_keys) == 1:
                key = absent_keys[0]
                self.fail(
                    "does_not_exist",
                    slug_name=self.slug_field,
                    value=smart_str(raw_by_key[key]),
                )
            joined = ", ".join(dict.fromkeys(smart_str(raw_by_key[key]) for key in absent_keys))
            self.fail("does_not_exist", slug_name=self.slug_field, value=joined)
            return
        if len(absent_keys) == 1:
            self.fail("does_not_exist", pk_value=raw_by_key[absent_keys[0]])
        joined = ", ".join(dict.fromkeys(str(raw_by_key[key]) for key in absent_keys))
        self.fail("does_not_exist", pk_value=joined)

    def _fetch(self, keys: Iterable) -> dict:
        cache = self._cache
        missing = list(dict.fromkeys(key for key in keys if key not in cache))
        if missing:
            by_key: dict[object, list] = defaultdict(list)
            lookup = f"{self.lookup_field}__in"
            for obj in self.get_queryset().filter(**{lookup: missing}):
                by_key[self._instance_key(obj)].append(obj)
            for key in missing:
                matches = by_key.get(key, [])
                if len(matches) > 1:
                    cache[key] = self._AMBIGUOUS
                else:
                    cache[key] = matches[0] if matches else None
        return cache


class PrimaryKeyRelatedField(BatchRelatedMixin, _PrimaryKeyRelatedField):
    """Batched `many=True` / `prime_related_fields`; scalar write/read matches DRF."""

    @override
    def _coerce_batch_key(self, value):
        if self.pk_field is not None:
            try:
                return self.pk_field.to_internal_value(value)
            except (ValidationError, TypeError, ValueError):
                self.fail("incorrect_type", data_type=type(value).__name__)
        if isinstance(value, bool):
            raise LookupCoercionError("incorrect_type", data_type=type(value).__name__)
        return value


class SlugRelatedField(BatchRelatedMixin, _SlugRelatedField):
    """Batched `many=True` / `prime_related_fields`; scalar write/read matches DRF."""

    @override
    def _coerce_batch_key(self, value):
        if isinstance(value, bool):
            raise LookupCoercionError("invalid")
        return value


class ManyRelatedField(_ManyRelatedField):
    """`BatchRelatedMixin` companion: one `lookup_many` per list on write."""

    @override
    def to_internal_value(self, data):
        if isinstance(data, (str, Mapping)) or not hasattr(data, "__iter__"):
            self.fail("not_a_list", input_type=type(data).__name__)
        data = list(data)
        if not self.allow_empty and not data:
            self.fail("empty")
        return self.child_relation.lookup_many(data)


_BATCH_FIELD_TYPES = (PrimaryKeyRelatedField, SlugRelatedField)


def prime_related_fields(serializer, items) -> None:
    """Preload all items for every batched relation field on `serializer`.

    Call before validating a list payload when not relying on per-item cache alone.
    Fields may implement ``prime_items(items, field_name=...)`` (e.g.
    :class:`~extensions.bulk_insert.hierarchy.fields.VirtualParentField`) or ``prime(values)``
    (:class:`BatchRelatedMixin`).
    """
    if not isinstance(items, list):
        return
    writable_fields = list(serializer._writable_fields)
    for field in writable_fields:
        many = isinstance(field, ManyRelatedField)
        relation = field.child_relation if many else field
        name = field.field_name
        prime_items = getattr(relation, "prime_items", None)
        if callable(prime_items):
            prime_items(items, field_name=name)
            continue
        if not isinstance(relation, _BATCH_FIELD_TYPES):
            continue
        values = []
        for item in items:
            if not isinstance(item, Mapping):
                raise TypeError(
                    f"prime_related_fields expects mapping items, got {type(item).__name__}."
                )
            value = item.get(name)
            if value is None:
                continue
            if not many:
                values.append(value)
            elif isinstance(value, list):
                values.extend(value)
        relation.prime(values)
