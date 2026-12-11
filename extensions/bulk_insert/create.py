from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping, MutableMapping
from typing import Any

from .helpers import (
    DEFAULT_PARENT_FIELD,
    DEFAULT_PARENT_TEMP_FIELD,
    DEFAULT_TEMP_CODE_FIELD,
    normalize_bulk_key,
)


def prepare_hierarchy_bulk_items(
    items: list,
    *,
    temp_code_field: str = DEFAULT_TEMP_CODE_FIELD,
    parent_field: str = DEFAULT_PARENT_FIELD,
    stash_field: str = DEFAULT_PARENT_TEMP_FIELD,
) -> None:
    """Mutate raw request items so in-batch ``parent`` refs survive FK validation.

    If ``parent`` equals another item's ``temp_code``, move it to ``stash_field`` and
    clear ``parent`` (external PK/code parents are left unchanged).
    """
    batch_codes: set[str] = set()
    for item in items:
        if not isinstance(item, Mapping):
            continue
        raw = item.get(temp_code_field)
        if raw is None or raw == "":
            continue
        batch_codes.add(normalize_bulk_key(raw))

    for item in items:
        if not isinstance(item, MutableMapping):
            continue
        parent_raw = item.get(parent_field)
        if parent_raw is None or parent_raw == "":
            item.pop(stash_field, None)
            continue
        parent_key = normalize_bulk_key(parent_raw)
        if parent_key in batch_codes:
            item[stash_field] = parent_key
            item[parent_field] = None
        else:
            item.pop(stash_field, None)


def hierarchy_batch_parent_map(
    items: list[Mapping],
    *,
    temp_code_field: str = DEFAULT_TEMP_CODE_FIELD,
    parent_field: str = DEFAULT_PARENT_FIELD,
    stash_field: str = DEFAULT_PARENT_TEMP_FIELD,
) -> dict[str, str | None]:
    """``temp_code → in-batch parent temp_code | None`` (external parents → ``None``)."""
    parent_map: dict[str, str | None] = {}
    batch_codes: set[str] = set()

    for item in items:
        raw = item.get(temp_code_field)
        if raw is None or raw == "":
            continue
        batch_codes.add(normalize_bulk_key(raw))

    for item in items:
        raw = item.get(temp_code_field)
        if raw is None or raw == "":
            continue
        code = normalize_bulk_key(raw)
        stashed = item.get(stash_field)
        if stashed is not None and stashed != "":
            parent_map[code] = normalize_bulk_key(stashed)
            continue
        parent_raw = item.get(parent_field)
        if parent_raw is None or parent_raw == "":
            parent_map[code] = None
            continue
        if hasattr(parent_raw, "pk"):
            parent_map[code] = None
            continue
        parent_key = normalize_bulk_key(parent_raw)
        parent_map[code] = parent_key if parent_key in batch_codes else None

    return parent_map


def hierarchy_topo_codes(parent_map: dict[str, str | None]) -> list[str]:
    """Parent-before-child ordering. Assumes the map is acyclic (post-validate)."""
    children: dict[str, list[str]] = {code: [] for code in parent_map}
    indegree: dict[str, int] = {code: 0 for code in parent_map}

    for code, parent in parent_map.items():
        if parent is None:
            continue
        if parent not in children:
            children[parent] = []
            indegree.setdefault(parent, 0)
        children[parent].append(code)
        indegree[code] = indegree.get(code, 0) + 1

    queue = deque(code for code, degree in indegree.items() if degree == 0)
    ordered: list[str] = []
    while queue:
        code = queue.popleft()
        ordered.append(code)
        for child in children.get(code, ()):
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)

    if len(ordered) != len(indegree):
        raise ValueError("hierarchy_topo_codes received a cyclic parent map")
    return ordered


def create_hierarchy_batch(
    create_one: Callable[[dict], Any],
    validated_data: list[dict],
    *,
    temp_code_field: str = DEFAULT_TEMP_CODE_FIELD,
    parent_field: str = DEFAULT_PARENT_FIELD,
    stash_field: str = DEFAULT_PARENT_TEMP_FIELD,
) -> list[Any]:
    """Create hierarchy items parent-first; return instances in **input** order.

    Each attrs dict must include ``temp_code``. In-batch parents come from
    ``stash_field`` (after :func:`prepare_hierarchy_bulk_items`) or from a raw
    ``parent`` value that matches another item's ``temp_code``. External
    ``parent`` values should already be model instances (or ``None``).

    ``create_one`` is typically ``list_serializer.child.create``.
    """
    by_code: dict[str, dict] = {}
    original_index: dict[str, int] = {}
    for index, attrs in enumerate(validated_data):
        raw = attrs.get(temp_code_field)
        if raw is None or raw == "":
            raise ValueError(f"validated_data[{index}] missing {temp_code_field!r}")
        code = normalize_bulk_key(raw)
        if code in by_code:
            raise ValueError(f"duplicate {temp_code_field}={code!r} in validated_data")
        by_code[code] = attrs
        original_index[code] = index

    parent_map = hierarchy_batch_parent_map(
        validated_data,
        temp_code_field=temp_code_field,
        parent_field=parent_field,
        stash_field=stash_field,
    )
    created: dict[str, Any] = {}

    for code in hierarchy_topo_codes(parent_map):
        attrs = dict(by_code[code])
        attrs.pop(temp_code_field, None)
        parent_temp = attrs.pop(stash_field, None)
        if parent_temp is not None and parent_temp != "":
            attrs[parent_field] = created[normalize_bulk_key(parent_temp)]
        elif parent_field in attrs:
            parent_val = attrs[parent_field]
            if parent_val is not None and not hasattr(parent_val, "pk"):
                parent_key = normalize_bulk_key(parent_val)
                if parent_key in created:
                    attrs[parent_field] = created[parent_key]
        created[code] = create_one(attrs)

    return [created[normalize_bulk_key(item[temp_code_field])] for item in validated_data]
