from __future__ import annotations

from collections.abc import Mapping

from django.utils.translation import gettext as _
from extensions.models.hierachy import HierarchyMixin
from extensions.serializers import ModelSerializer, Serializer
from extensions.sequence import PrefixedSequenceField

from ..helpers import (
    DEFAULT_PARENT_FIELD,
    DEFAULT_PARENT_TEMP_FIELD,
    DEFAULT_TEMP_CODE_FIELD,
    BulkErrorList,
    empty_bulk_errors,
    normalize_bulk_key,
    raise_bulk_errors,
)


def _temp_code_field_name(serializer: Serializer) -> str:
    return str(getattr(serializer, "bulk_temp_code_field", DEFAULT_TEMP_CODE_FIELD))


def _parent_field_name(serializer: Serializer) -> str:
    return str(getattr(serializer, "bulk_parent_field", DEFAULT_PARENT_FIELD))


def _prefixed_sequence_prefixes(model) -> tuple[str, ...]:
    return tuple(
        field.prefix
        for field in model._meta.get_fields()
        if isinstance(field, PrefixedSequenceField) and field.prefix
    )


def collect_hierarchy_batch_errors(serializer: Serializer, items: list) -> BulkErrorList:
    """Validate hierarchy bulk items keyed by request-only ``temp_code``.

    * ``temp_code`` is required, unique in the batch, and must not use any
      :class:`~extensions.sequence.PrefixedSequenceField` prefix on the model
      (so it cannot collide with generated codes / external code parents).
    * ``parent`` may reference another item's ``temp_code`` **or** an external
      PK/code. After :func:`~extensions.bulk_insert.create.prepare_hierarchy_bulk_items`,
      in-batch parents live in ``parent_temp_code``; only those edges participate
      in cycle detection. External ``parent`` values are checked against the
      primed relation-field cache when present.

    Returns ListSerializer-shaped errors (one dict per item). No-op only when the
    serializer omits the temp-code field.

    Raises:
        TypeError: if ``serializer`` is not a :class:`~extensions.serializers.ModelSerializer`
            whose ``Meta.model`` subclasses
            :class:`~extensions.models.hierachy.HierarchyMixin`.
    """
    if not isinstance(serializer, ModelSerializer):
        raise TypeError(
            "collect_hierarchy_batch_errors requires a ModelSerializer child, "
            f"got {type(serializer).__name__}."
        )
    model = serializer.Meta.model
    if not issubclass(model, HierarchyMixin):
        raise TypeError(
            "collect_hierarchy_batch_errors requires a HierarchyMixin model, "
            f"got {model.__name__}."
        )

    errors = empty_bulk_errors(items)
    code_name = _temp_code_field_name(serializer)
    parent_name = _parent_field_name(serializer)
    stash_name = str(getattr(serializer, "bulk_parent_temp_field", DEFAULT_PARENT_TEMP_FIELD))
    if code_name not in serializer.fields:
        return errors

    prefixes = _prefixed_sequence_prefixes(model)
    code_to_index: dict[str, int] = {}

    missing_msg = _("This field is required.")
    dup_msg = _("Duplicate temp_code in batch.")
    prefix_msg = _("temp_code must not use the model PrefixedSequenceField prefix.")

    for index, item in enumerate(items):
        if not isinstance(item, Mapping):
            continue
        raw_code = item.get(code_name)
        if raw_code is None or raw_code == "":
            errors[index][code_name] = [missing_msg]
            continue
        key = normalize_bulk_key(raw_code)
        item_errors: dict[str, list[str]] = {}
        if any(key.startswith(prefix) for prefix in prefixes):
            item_errors[code_name] = [prefix_msg]
        if key in code_to_index:
            item_errors.setdefault(code_name, []).append(dup_msg)
            prior = code_to_index[key]
            prior_errs = errors[prior].setdefault(code_name, [])
            if dup_msg not in prior_errs:
                prior_errs.append(dup_msg)
        else:
            code_to_index[key] = index
        if item_errors:
            for field_name, messages in item_errors.items():
                errors[index].setdefault(field_name, []).extend(messages)

    batch_codes = set(code_to_index)
    # temp_code → in-batch parent temp_code, or None for root / external parent
    parent_map: dict[str, str | None] = {}
    parent_field = serializer.fields.get(parent_name)
    parent_cache = getattr(parent_field, "_cache", None) if parent_field is not None else None

    for index, item in enumerate(items):
        if not isinstance(item, Mapping):
            continue
        raw_code = item.get(code_name)
        if raw_code is None or raw_code == "":
            continue
        code_key = normalize_bulk_key(raw_code)
        if code_to_index.get(code_key) != index:
            continue

        stashed = item.get(stash_name)
        parent_raw = item.get(parent_name)

        if stashed is not None and stashed != "":
            parent_key = normalize_bulk_key(stashed)
            if parent_key == code_key:
                errors[index].setdefault(parent_name, []).append(_("A node cannot be its own parent."))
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
            errors[index].setdefault(parent_name, []).append(_("A node cannot be its own parent."))
            parent_map[code_key] = None
            continue

        if parent_key in batch_codes:
            parent_map[code_key] = parent_key
            continue

        parent_map[code_key] = None
        if parent_cache is not None and parent_key in parent_cache and parent_cache[parent_key] is None:
            errors[index].setdefault(parent_name, []).append(
                _('Invalid pk "{pk_value}" - object does not exist.').format(pk_value=parent_raw)
            )

    for code_key in _nodes_in_batch_parent_cycles(parent_map):
        index = code_to_index.get(code_key)
        if index is None:
            continue
        field_errors = errors[index]
        if parent_name not in field_errors:
            field_errors[parent_name] = [_("Parent chain forms a cycle within the batch.")]

    return errors


def _nodes_in_batch_parent_cycles(parent_map: dict[str, str | None]) -> set[str]:
    """Return ``temp_code`` keys that participate in an in-batch parent cycle.

    ``parent_map`` maps each code to its in-batch parent code, or ``None`` when
    the parent is external / missing (those edges are not cycle participants).
    """
    cyclic: set[str] = set()
    visited: set[str] = set()
    for start in parent_map:
        if start in visited:
            continue
        path: list[str] = []
        # node → index in ``path`` for the current DFS walk (cycle slice lookup)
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


def validate_hierarchy_batch(child: Serializer, items: list) -> None:
    """Bulk validator: raise on hierarchy temp-code / parent batch errors."""
    raise_bulk_errors(collect_hierarchy_batch_errors(child, items))
