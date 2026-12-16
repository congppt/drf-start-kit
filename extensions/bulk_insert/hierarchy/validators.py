from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from rest_framework.serializers import Serializer

from django.utils.translation import gettext as _
from extensions.sequence import PrefixedSequenceField
from extensions.serializers.model import ModelSerializer

from ..errors import (
    BulkErrorList,
    empty_bulk_errors,
    flag_non_mapping_item_errors,
    raise_bulk_errors,
)
from ..values import none_if_blank, normalize_bulk_key


def _prefixed_sequence_prefixes(model) -> tuple[str, ...]:
    return tuple(
        field.prefix
        for field in model._meta.get_fields()
        if isinstance(field, PrefixedSequenceField) and field.prefix
    )


def _existing_parent_targets(model, parent_keys: list[Any], *, lookup_field: str) -> set[str]:
    """Return normalized target-field values that already exist for ``parent_keys``."""
    if not parent_keys:
        return set()
    return {
        normalize_bulk_key(value)
        for value in model._default_manager.filter(**{f"{lookup_field}__in": parent_keys}).values_list(
            lookup_field, flat=True
        )
    }


def _virtual_parent_field(serializer: Serializer):
    """Return ``(field_name, field)`` for the bound VirtualParentField, if any."""
    from .fields import VirtualParentField

    return next(
        (
            (name, field)
            for name, field in serializer.fields.items()
            if isinstance(field, VirtualParentField)
        ),
        (None, None),
    )


def collect_hierarchy_batch_errors(serializer: Serializer, items: list) -> BulkErrorList:
    """Validate hierarchy bulk items keyed by request-only ``virtual_id``.

    * ``virtual_id`` is a temporary PK for the batch: required, unique, and must not
      use any :class:`~extensions.sequence.PrefixedSequenceField` prefix on the model.
    * ``virtual_parent`` is either another item's earlier ``virtual_id`` (parent must
      appear **before** the child) or an existing parent identity: the model's
      PrefixedSequenceField value when present, else ``pk`` (from the bound field's
      ``slug_field``).

    The parent-before-child rule is part of the public batch contract: create on
    :class:`~extensions.bulk_insert.hierarchy.serializers.BulkInsertHierarchySerializer`
    resolves in-batch parents in payload order and does not re-sort. Forward
    references must fail here, not at insert time.

    Returns ListSerializer-shaped errors (one dict per item). No-op only when the
    serializer omits the ``virtual_id`` field.

    Raises:
        TypeError: if ``serializer`` is not a :class:`~extensions.serializers.ModelSerializer`.
    """
    if not isinstance(serializer, ModelSerializer):
        raise TypeError(
            "collect_hierarchy_batch_errors requires a ModelSerializer child, "
            f"got {type(serializer).__name__}."
        )
    model = serializer.Meta.model

    errors = empty_bulk_errors(items)
    flag_non_mapping_item_errors(items, errors)

    parent_field_name, parent_field = _virtual_parent_field(serializer)
    if parent_field is None:
        raise TypeError(
            "collect_hierarchy_batch_errors requires a VirtualParentField on the serializer."
        )
    pk_field_name = parent_field.virtual_pk_field
    if pk_field_name not in serializer.fields:
        return errors

    prefixes = _prefixed_sequence_prefixes(model)
    lookup_field = (
        getattr(parent_field, "lookup_field", None)
        or getattr(parent_field, "slug_field", None)
        or "pk"
    )
    pk_to_index: dict[str, int] = {}

    missing_msg = _("This field is required.")
    dup_msg = _("Duplicate virtual_id in batch.")
    prefix_msg = _("virtual_id must not use the model PrefixedSequenceField prefix.")
    forward_msg = _("Parent must appear before its children in the batch.")

    # Bulk validate virtual pks
    for index, item in enumerate(items):
        if not isinstance(item, Mapping):
            continue  # already flagged above
        raw_virtual_pk = none_if_blank(item.get(pk_field_name))
        if raw_virtual_pk is None:
            errors[index][pk_field_name] = [missing_msg]
            continue
        virtual_pk = normalize_bulk_key(raw_virtual_pk)
        item_errors: dict[str, list[str]] = {}
        if any(virtual_pk.startswith(prefix) for prefix in prefixes):
            item_errors[pk_field_name] = [prefix_msg]
        if virtual_pk in pk_to_index:
            item_errors.setdefault(pk_field_name, []).append(dup_msg)
            prior = pk_to_index[virtual_pk]
            prior_errs = errors[prior].setdefault(pk_field_name, [])
            if dup_msg not in prior_errs:
                prior_errs.append(dup_msg)
        else:
            pk_to_index[virtual_pk] = index
        if item_errors:
            for field_name, messages in item_errors.items():
                errors[index].setdefault(field_name, []).extend(messages)

    # Bulk validate virtual parents
    seen: set[str] = set()
    pending_db: list[tuple[int, str, Any]] = []

    for index, item in enumerate(items):
        if not isinstance(item, Mapping):
            continue  # already flagged above
        raw_virtual_pk = none_if_blank(item.get(pk_field_name))
        if raw_virtual_pk is None:
            continue
        pk = normalize_bulk_key(raw_virtual_pk)
        if pk_to_index.get(pk) != index:
            continue

        if parent_field_name is None:
            seen.add(pk)
            continue

        parent_raw = none_if_blank(item.get(parent_field_name))
        if parent_raw is None:
            seen.add(pk)
            continue

        parent_key = normalize_bulk_key(parent_raw)
        if parent_key == pk:
            errors[index].setdefault(parent_field_name, []).append(_("A node cannot be its own parent."))
            seen.add(pk)
            continue

        if parent_key in seen:
            seen.add(pk)
            continue

        if parent_key in pk_to_index:
            errors[index].setdefault(parent_field_name, []).append(forward_msg)
        else:
            pending_db.append((index, parent_key, parent_raw))
        seen.add(pk)

    # Bulk validate db parents
    if pending_db:
        existing = _existing_parent_targets(
            model,
            [raw for _, _, raw in pending_db],
            lookup_field=lookup_field,
        )
        for index, parent_key, parent_raw in pending_db:
            if parent_key in existing:
                continue
            if lookup_field == "pk":
                message = _('Invalid pk "{pk_value}" - object does not exist.').format(
                    pk_value=parent_raw
                )
            else:
                message = _("Object with {slug_name}={value} does not exist.").format(
                    slug_name=lookup_field,
                    value=parent_raw,
                )
            errors[index].setdefault(parent_field_name, []).append(message)

    return errors


def validate_hierarchy_batch(child: Serializer, items: list) -> None:
    """Bulk validator: raise on hierarchy virtual_id / virtual_parent batch errors."""
    raise_bulk_errors(collect_hierarchy_batch_errors(child, items))
