from collections.abc import Iterable, Mapping

from drf_spectacular.extensions import OpenApiSerializerFieldExtension
from rest_framework import relations
from rest_framework.relations import MANY_RELATION_KWARGS

from django.core.exceptions import ImproperlyConfigured
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import UniqueConstraint
from django.utils.translation import gettext_lazy as _


class RelatedField(relations.RelatedField):
    """Foreign-key lookup by `lookup_field`.

    Concrete field (subclasses DRF's `rest_framework.relations.RelatedField`), intended as a
    drop-in alternative to `PrimaryKeyRelatedField` / `SlugRelatedField` when you need to
    resolve many values in one go:

    - `lookup_field`: `"pk"` (default) or a unique column (`"code"`, ...), matched exactly.
      Non-unique columns raise `ImproperlyConfigured` at declaration time.
    - `many=True` uses `ManyRelatedField`: the whole list in one `IN` query (instead of DRF's
      child field per item, each doing `queryset.get()`), preserves order, reports all missing
      values.
    - `cached=True` keeps lookups on the field instance so repeat access does not re-query. Call
      `prime_related_fields` before validating a list payload so each cached field uses one query.
      The cache lives on the serializer instance (DRF deep-copies fields on each construction).

    For a single non-cached FK there is no benefit over `PrimaryKeyRelatedField` — use DRF's field.
    """

    default_error_messages = {
        "does_not_exist": _("Does not exist: {value}."),
        "invalid": _("Invalid value."),
    }

    def __init__(self, lookup_field: str = "pk", cached: bool = False, **kwargs):
        self.lookup_field = lookup_field
        self.cached = cached
        self._cache: dict = {}
        super().__init__(**kwargs)
        if self.queryset is not None:
            self._check_unique(self.queryset.model)

    @classmethod
    def many_init(cls, *args, **kwargs):
        list_kwargs = {"child_relation": cls(*args, **kwargs)}
        list_kwargs.update({key: value for key, value in kwargs.items() if key in MANY_RELATION_KWARGS})
        return ManyRelatedField(**list_kwargs)

    def _check_unique(self, model):
        if self.lookup_field == "pk" or model._meta.get_field(self.lookup_field).unique:
            return
        for constraint in model._meta.constraints:
            if (
                isinstance(constraint, UniqueConstraint)
                and constraint.condition is None
                and tuple(constraint.fields) == (self.lookup_field,)
            ):
                return
        raise ImproperlyConfigured(
            _("%(class_name)s: `%(model_name)s.%(lookup_field)s` is not unique — one value may match multiple rows.")
            % {
                "class_name": type(self).__name__,
                "model_name": model.__name__,
                "lookup_field": self.lookup_field,
            }
        )

    def use_pk_only_optimization(self):
        # Same as PrimaryKeyRelatedField: representation uses pk only, skip fetching related rows.
        return self.lookup_field == "pk"

    def to_representation(self, value):
        return getattr(value, self.lookup_field)

    def to_internal_value(self, data):
        return self.lookup_many([data])[0]

    def lookup_many(self, data: list) -> list:
        """Map input values to model instances in order; fail with every missing value."""
        try:
            keys = [self._key(value) for value in data]
        except ValueError:
            self.fail("invalid")
        found = self._fetch(keys)
        absent = [str(value) for value, key in zip(data, keys) if found.get(key) is None]
        if absent:
            self.fail("does_not_exist", value=", ".join(dict.fromkeys(absent)))
        return [found[key] for key in keys]

    def prime(self, values: Iterable):
        """Preload a batch into the cache (skip wrong types — validation reports those later)."""
        keys = []
        for value in values:
            try:
                keys.append(self._key(value))
            except ValueError:
                continue
        self._fetch(keys)

    def _key(self, value):
        """Convert inbound value to a lookup key; raise `ValueError` on wrong type."""
        if isinstance(value, bool) or not isinstance(value, (str, int)):
            raise ValueError
        model = self.get_queryset().model
        model_field = model._meta.pk if self.lookup_field == "pk" else model._meta.get_field(self.lookup_field)
        try:
            return model_field.to_python(value)
        except DjangoValidationError as exc:
            raise ValueError from exc

    def _fetch(self, keys: Iterable) -> dict:
        """Map keys to instances (`None` if missing); query only keys not already known."""
        cache = self._cache if self.cached else {}
        missing = list(dict.fromkeys(key for key in keys if key not in cache))
        if missing:
            found = {
                self._key(getattr(obj, self.lookup_field)): obj
                for obj in self.get_queryset().filter(**{f"{self.lookup_field}__in": missing})
            }
            for key in missing:
                cache[key] = found.get(key)
        return cache


class ManyRelatedField(relations.ManyRelatedField):
    """Companion for `RelatedField(many=True)`: resolve the full list in one query.

    DRF's per-item loop is replaced for writes; representation, form data, `allow_empty`, and
    array schema behaviour stay DRF's.
    """

    def to_internal_value(self, data):
        if isinstance(data, (str, Mapping)) or not hasattr(data, "__iter__"):
            self.fail("not_a_list", input_type=type(data).__name__)
        data = list(data)
        if not self.allow_empty and not data:
            self.fail("empty")
        return self.child_relation.lookup_many(data)


class RelatedFieldSchema(OpenApiSerializerFieldExtension):
    """OpenAPI schema as string (`many=True` is wrapped as an array by drf-spectacular)."""

    target_class = RelatedField

    def map_serializer_field(self, auto_schema, direction):
        return {"type": "string"}


def prime_related_fields(serializer, rows) -> None:
    """Preload all rows for every `RelatedField(cached=True)` on `serializer`.

    One query per field, regardless of row count.
    """
    if not isinstance(rows, list):
        return
    for name, field in serializer.fields.items():
        many = isinstance(field, ManyRelatedField)
        relation = field.child_relation if many else field
        if field.read_only or not isinstance(relation, RelatedField) or not relation.cached:
            continue
        values = []
        for row in rows:
            value = row.get(name) if isinstance(row, Mapping) else None
            if value is None:
                continue
            if not many:
                values.append(value)
            elif isinstance(value, list):
                values.extend(value)
        relation.prime(values)
