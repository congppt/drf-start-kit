from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, NamedTuple

from rest_framework.serializers import Serializer
from rest_framework.settings import api_settings

from django.db.models import Q, UniqueConstraint
from django.utils.translation import gettext as _
from extensions.serializers.model import ModelSerializer

from ..errors import (
    BulkErrorList,
    empty_bulk_errors,
    flag_non_mapping_item_errors,
    raise_bulk_errors,
)
from ..values import none_if_blank, normalize_bulk_key


class BulkUniqueCheck(NamedTuple):
    """One uniqueness rule mapped onto writable serializer fields.

    * ``serializer_fields`` — request/serializer keys used to read item values
      (same order as ``model_fields``; length may be > 2 for composite uniques).
    * ``model_fields`` — ORM column names for DB lookups.
    * ``condition`` — optional partial ``UniqueConstraint`` ``Q``, else ``None``.
    """

    serializer_fields: tuple[str, ...]
    model_fields: tuple[str, ...]
    condition: Q | None = None


def _writable_fields_by_source(serializer: Serializer) -> dict[str, str]:
    """``model field source → serializer field name`` for writable fields only."""
    mapping: dict[str, str] = {}
    for field in serializer._writable_fields:
        source = field.source
        if not source or source == "*" or "." in source:
            continue
        mapping[source] = field.field_name
    return mapping


def _writable_unique_checks(serializer: Serializer, model) -> list[BulkUniqueCheck]:
    """Writable unique rules for in-batch + database duplicate checks.

    Covers ``unique=True`` fields, ``unique_together``, and field-based
    :class:`~django.db.models.UniqueConstraint` entries on ``model`` and its
    concrete parents (multi-table inheritance), matching Django/DRF discovery.
    Expression constraints (e.g. ``Lower("email")``) are skipped.
    """
    checks: list[BulkUniqueCheck] = []
    seen: set[tuple[str, ...]] = set()
    source_to_name = _writable_fields_by_source(serializer)

    def add(model_names: Iterable[str], *, condition: Q | None = None) -> None:
        model_fields = tuple(model_names)
        serializer_names: list[str] = []
        for model_name in model_fields:
            serializer_name = source_to_name.get(model_name)
            if serializer_name is None:
                return
            serializer_names.append(serializer_name)
        key = tuple(serializer_names)
        if key in seen:
            return
        seen.add(key)
        checks.append(
            BulkUniqueCheck(
                serializer_fields=key,
                model_fields=model_fields,
                condition=condition,
            )
        )

    # ``all_parents``: full MTI chain. Abstract parents already contribute fields
    # on the child; concrete parents keep their own Meta.unique_* locally.
    for model_class in (model, *model._meta.all_parents):
        for field in model_class._meta.local_fields:
            if field.unique:
                add((field.name,))

        for unique_together in model_class._meta.unique_together:
            add(unique_together)

        for constraint in model_class._meta.constraints:
            if not isinstance(constraint, UniqueConstraint):
                continue
            if constraint.expressions or not constraint.fields:
                continue
            add(constraint.fields, condition=constraint.condition)

    return checks


def _unique_batch_error_message(field_names: tuple[str, ...]) -> tuple[str, str]:
    """Return ``(error_key, message)`` for an in-batch unique collision."""
    if len(field_names) == 1:
        return field_names[0], _("Duplicate value in batch.")
    return (
        api_settings.NON_FIELD_ERRORS_KEY,
        _("The fields {field_names} must form a unique set within the batch.").format(
            field_names=", ".join(field_names)
        ),
    )


def _unique_db_error_message(field_names: tuple[str, ...]) -> tuple[str, str]:
    """Return ``(error_key, message)`` for a database unique collision (DRF-shaped)."""
    if len(field_names) == 1:
        return field_names[0], _("This field must be unique.")
    return (
        api_settings.NON_FIELD_ERRORS_KEY,
        _("The fields {field_names} must make a unique set.").format(
            field_names=", ".join(field_names)
        ),
    )


def _item_unique_values(item: object, serializer_fields: tuple[str, ...]) -> tuple[Any, ...] | None:
    """Return raw unique-check values from ``item``, or ``None`` if skipped.

    Skip when ``item`` is not a mapping (caller flags those separately), any
    required field is missing, or any value is ``None`` after ``none_if_blank``
    (same null/blank policy as Django unique checks).

    The returned tuple is aligned with ``serializer_fields`` and may have length
    > 2 for composite unique constraints.
    """
    if not isinstance(item, Mapping):
        return None
    values: list[Any] = []
    for name in serializer_fields:
        if name not in item:
            return None
        raw = item[name]
        raw = none_if_blank(raw)
        if raw is None:
            return None
        values.append(raw)
    return tuple(values)


def _append_unique_error(errors: BulkErrorList, index: int, error_key: str, message: str) -> None:
    """Append ``message`` under ``errors[index][error_key]`` if not already present.

    One field may accumulate multiple distinct messages (e.g. in-batch duplicate
    and database collision on the same item).
    """
    messages = errors[index].setdefault(error_key, [])
    if message not in messages:
        messages.append(message)


def _flag_batch_unique_duplicates(
    check: BulkUniqueCheck,
    items: list,
    errors: BulkErrorList,
) -> None:
    """Mark items that share the same unique key with another item in ``items``.

    Both the first occurrence and later duplicates are flagged so ListSerializer-
    shaped errors expose the collision on every involved index. Database checks
    still run afterward; an item may carry both batch and DB messages.
    """
    error_key, message = _unique_batch_error_message(check.serializer_fields)
    # normalized composite key (len == len(check.serializer_fields)) → first item index
    seen: dict[tuple[str, ...], int] = {}
    for index, item in enumerate(items):
        values = _item_unique_values(item, check.serializer_fields)
        if values is None:
            continue
        key = tuple(normalize_bulk_key(value) for value in values)
        if key in seen:
            _append_unique_error(errors, index, error_key, message)
            # also flag error on first occurence
            _append_unique_error(errors, seen[key], error_key, message)
        else:
            seen[key] = index


def _flag_db_unique_conflicts(
    model,
    check: BulkUniqueCheck,
    items: list,
    errors: BulkErrorList,
) -> None:
    """Mark items whose unique key already exists in ``model``'s default manager.

    Uses one ``__in`` query for single-field rules, or one ``Q``-OR query for
    composite rules. Honors ``check.condition`` when the rule came from a
    partial :class:`~django.db.models.UniqueConstraint`.
    """
    # (item_index, raw value tuple aligned with check.serializer_fields / model_fields)
    indexed: list[tuple[int, tuple[Any, ...]]] = []
    for index, item in enumerate(items):
        values = _item_unique_values(item, check.serializer_fields)
        if values is None:
            continue
        indexed.append((index, values))
    if not indexed:
        return

    error_key, message = _unique_db_error_message(check.serializer_fields)
    queryset = model._default_manager.all()
    if check.condition is not None:
        queryset = queryset.filter(check.condition)
    # Unique constraint
    if len(check.model_fields) == 1:
        model_field = check.model_fields[0]
        existing = {
            normalize_bulk_key(value)
            for value in queryset.filter(
                **{f"{model_field}__in": [values[0] for _, values in indexed]}
            ).values_list(model_field, flat=True)
        }
        for index, values in indexed:
            if normalize_bulk_key(values[0]) in existing:
                _append_unique_error(errors, index, error_key, message)
        return
    # Unique together constraint
    query = Q()
    for _, values in indexed:
        # values order matches check.model_fields
        query |= Q(**dict(zip(check.model_fields, values, strict=True)))
    existing = {
        # normalized DB tuple in model_fields order
        tuple(normalize_bulk_key(value) for value in item_values)
        for item_values in queryset.filter(query).values_list(*check.model_fields)
    }
    for index, values in indexed:
        key = tuple(normalize_bulk_key(value) for value in values)
        if key in existing:
            _append_unique_error(errors, index, error_key, message)


def collect_duplicate_unique_errors(
    serializer: Serializer,
    items: list,
) -> BulkErrorList:
    """Collect unique-constraint errors for a bulk create payload.

    For each writable unique rule on the child model (and MTI parents):

    1. Flag keys duplicated inside ``items``.
    2. Flag keys that already exist in the database.

    Returns a ListSerializer-shaped list: one dict per input item (``{}`` if
    clean).

    Raises:
        TypeError: if ``serializer`` is not a :class:`~extensions.serializers.ModelSerializer`.
    """
    if not isinstance(serializer, ModelSerializer):
        raise TypeError(
            "collect_duplicate_unique_errors requires a ModelSerializer child, "
            f"got {type(serializer).__name__}."
        )
    model = serializer.Meta.model

    errors = empty_bulk_errors(items)
    flag_non_mapping_item_errors(items, errors)
    for check in _writable_unique_checks(serializer, model):
        # BulkUniqueCheck: serializer_fields, model_fields, optional condition
        _flag_batch_unique_duplicates(check, items, errors)
        _flag_db_unique_conflicts(model, check, items, errors)
    return errors


def validate_duplicate_uniques(child: Serializer, items: list) -> None:
    """Bulk validator: raise if ``items`` violate writable unique rules (batch or DB)."""
    raise_bulk_errors(collect_duplicate_unique_errors(child, items))
