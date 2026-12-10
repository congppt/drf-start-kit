from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any
from uuid import UUID

from rest_framework.exceptions import ValidationError

from django.core.exceptions import ValidationError as DjangoValidationError
from extensions.models.hierachy import HierarchyMixin
from extensions.serializers import ModelSerializer, Serializer
from extensions.sequence import PrefixedSequenceField

BulkValidateFn = Callable[[Serializer, list], None]

DEFAULT_TEMP_CODE_FIELD = "temp_code"
DEFAULT_PARENT_FIELD = "parent"
DEFAULT_PARENT_TEMP_FIELD = "parent_temp_code"


def merge_bulk_errors(*parts: dict[int, dict[str, list[str]]]) -> dict[int, dict[str, list[str]]]:
    errors: dict[int, dict[str, list[str]]] = {}
    for part in parts:
        for index, detail in part.items():
            merged = errors.setdefault(index, {})
            for field_name, messages in detail.items():
                merged.setdefault(field_name, []).extend(messages)
    return errors


def raise_bulk_errors(errors: dict[int, dict[str, list[str]]]) -> None:
    if errors:
        raise ValidationError(errors)


def run_bulk_validate(child: Serializer, rows: list, validate: BulkValidateFn) -> None:
    try:
        validate(child, rows)
    except DjangoValidationError as exc:
        detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        raise ValidationError(detail=detail) from exc


def child_model(serializer: Serializer):
    if not isinstance(serializer, ModelSerializer):
        return None
    meta = getattr(serializer, "Meta", None)
    return getattr(meta, "model", None)


def normalize_bulk_key(value: Any) -> str:
    if isinstance(value, UUID):
        return str(value)
    return str(value)


def writable_bulk_pk_name(serializer: Serializer, model) -> str | None:
    pk_name = model._meta.pk.name
    field = serializer.fields.get(pk_name)
    if field is not None and not field.read_only:
        return pk_name
    bulk_pk = getattr(serializer, "bulk_primary_key_field", None)
    if bulk_pk and bulk_pk in serializer.fields and not serializer.fields[bulk_pk].read_only:
        return str(bulk_pk)
    return None


def temp_code_field_name(serializer: Serializer) -> str:
    return str(getattr(serializer, "bulk_temp_code_field", DEFAULT_TEMP_CODE_FIELD))


def parent_field_name(serializer: Serializer) -> str:
    return str(getattr(serializer, "bulk_parent_field", DEFAULT_PARENT_FIELD))


def prefixed_sequence_prefixes(model) -> tuple[str, ...]:
    return tuple(
        field.prefix
        for field in model._meta.get_fields()
        if isinstance(field, PrefixedSequenceField) and field.prefix
    )


def collect_duplicate_writable_pk_errors(
    serializer: Serializer,
    rows: list,
) -> dict[int, dict[str, list[str]]]:
    model = child_model(serializer)
    if model is None:
        return {}
    pk_name = writable_bulk_pk_name(serializer, model)
    if pk_name is None:
        return {}

    seen: dict[str, int] = {}
    errors: dict[int, dict[str, list[str]]] = {}
    message = "Duplicate primary key in batch."
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping) or pk_name not in row:
            continue
        key = normalize_bulk_key(row[pk_name])
        if key in seen:
            errors[index] = {pk_name: [message]}
            prior = seen[key]
            if prior not in errors:
                errors[prior] = {pk_name: [message]}
        else:
            seen[key] = index
    return errors


def collect_hierarchy_batch_errors(serializer: Serializer, rows: list) -> dict[int, dict[str, list[str]]]:
    """Validate hierarchy bulk rows keyed by request-only ``temp_code``.

    * ``temp_code`` is required, unique in the batch, and must not use any
      :class:`~extensions.sequence.PrefixedSequenceField` prefix on the model
      (so it cannot collide with generated codes / external code parents).
    * ``parent`` may reference another row's ``temp_code`` **or** an external
      PK/code. After :func:`~extensions.bulk_insert.create.prepare_hierarchy_bulk_rows`,
      in-batch parents live in ``parent_temp_code``; only those edges participate
      in cycle detection. External ``parent`` values are checked against the
      primed relation-field cache when present.
    """
    model = child_model(serializer)
    if model is None or not issubclass(model, HierarchyMixin):
        return {}

    code_name = temp_code_field_name(serializer)
    parent_name = parent_field_name(serializer)
    stash_name = str(getattr(serializer, "bulk_parent_temp_field", DEFAULT_PARENT_TEMP_FIELD))
    if code_name not in serializer.fields:
        return {}

    prefixes = prefixed_sequence_prefixes(model)
    errors: dict[int, dict[str, list[str]]] = {}
    code_to_index: dict[str, int] = {}

    missing_msg = "This field is required."
    dup_msg = "Duplicate temp_code in batch."
    prefix_msg = "temp_code must not use the model PrefixedSequenceField prefix."

    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            continue
        raw_code = row.get(code_name)
        if raw_code is None or raw_code == "":
            errors[index] = {code_name: [missing_msg]}
            continue
        key = normalize_bulk_key(raw_code)
        row_errors: dict[str, list[str]] = {}
        if any(key.startswith(prefix) for prefix in prefixes):
            row_errors[code_name] = [prefix_msg]
        if key in code_to_index:
            row_errors.setdefault(code_name, []).append(dup_msg)
            prior = code_to_index[key]
            prior_errs = errors.setdefault(prior, {}).setdefault(code_name, [])
            if dup_msg not in prior_errs:
                prior_errs.append(dup_msg)
        else:
            code_to_index[key] = index
        if row_errors:
            errors[index] = row_errors

    batch_codes = set(code_to_index)
    parent_map: dict[str, str | None] = {}
    parent_field = serializer.fields.get(parent_name)
    parent_cache = getattr(parent_field, "_cache", None) if parent_field is not None else None

    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            continue
        raw_code = row.get(code_name)
        if raw_code is None or raw_code == "":
            continue
        code_key = normalize_bulk_key(raw_code)
        if code_to_index.get(code_key) != index:
            continue

        stashed = row.get(stash_name)
        parent_raw = row.get(parent_name)

        if stashed is not None and stashed != "":
            parent_key = normalize_bulk_key(stashed)
            if parent_key == code_key:
                errors.setdefault(index, {}).setdefault(parent_name, []).append(
                    "A node cannot be its own parent."
                )
                parent_map[code_key] = None
            elif parent_key in batch_codes:
                parent_map[code_key] = parent_key
            else:
                parent_map[code_key] = None
            continue

        if parent_raw is None or parent_raw == "":
            parent_map[code_key] = None
            continue

        parent_key = normalize_bulk_key(parent_raw)
        if parent_key == code_key:
            errors.setdefault(index, {}).setdefault(parent_name, []).append(
                "A node cannot be its own parent."
            )
            parent_map[code_key] = None
            continue

        if parent_key in batch_codes:
            parent_map[code_key] = parent_key
            continue

        parent_map[code_key] = None
        if parent_cache is not None and parent_key in parent_cache and parent_cache[parent_key] is None:
            errors.setdefault(index, {}).setdefault(parent_name, []).append(
                f'Invalid pk "{parent_raw}" - object does not exist.'
            )

    for code_key in _nodes_in_batch_parent_cycles(parent_map):
        index = code_to_index.get(code_key)
        if index is None:
            continue
        field_errors = errors.setdefault(index, {})
        if parent_name not in field_errors:
            field_errors[parent_name] = ["Parent chain forms a cycle within the batch."]

    return errors


def _nodes_in_batch_parent_cycles(parent_map: dict[str, str | None]) -> set[str]:
    cyclic: set[str] = set()
    visited: set[str] = set()
    for start in parent_map:
        if start in visited:
            continue
        path: list[str] = []
        index_by_node: dict[str, int] = {}
        node: str | None = start
        while node is not None:
            batch_parent = parent_map.get(node)
            if batch_parent is None:
                break
            if node in index_by_node:
                cyclic.update(path[index_by_node[node] :])
                break
            if node in visited:
                break
            index_by_node[node] = len(path)
            path.append(node)
            node = batch_parent
        visited.update(path)
    return cyclic


def validate_duplicate_writable_pks(child: Serializer, rows: list) -> None:
    raise_bulk_errors(collect_duplicate_writable_pk_errors(child, rows))


def validate_hierarchy_batch(child: Serializer, rows: list) -> None:
    raise_bulk_errors(collect_hierarchy_batch_errors(child, rows))
