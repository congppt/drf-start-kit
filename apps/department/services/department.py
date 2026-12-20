"""Department use cases.

Status is written through ``is_active`` — ``True`` maps to ``ACTIVE``, ``False``
to ``INACTIVE`` — and cascades to descendants:

* deactivating — ``ACTIVE`` descendants become ``CASCADED_INACTIVE``;
* activating — ``CASCADED_INACTIVE`` descendants become ``ACTIVE``.

A unit deactivated on its own (``INACTIVE``) is never reactivated by an
ancestor and is never rewritten while inactive.

Invariant: an ``ACTIVE`` department needs an ``ACTIVE`` parent. The cascade
maintains it (deactivating a node takes its whole active subtree down), so
checking the immediate parent is sufficient.
"""

from typing import Final

from django.db import transaction
from django.utils.translation import gettext_lazy as _
from extensions.exceptions.application import Conflict

from ..models import Department, DepartmentStatus


class _Unset:
    """Marks an omitted argument, so ``parent=None`` still means "move to root"."""

    __slots__ = ()


UNSET: Final = _Unset()

# new status -> (descendant status to rewrite, status it becomes)
_CASCADE: dict[DepartmentStatus, tuple[DepartmentStatus, DepartmentStatus]] = {
    DepartmentStatus.ACTIVE: (DepartmentStatus.CASCADED_INACTIVE, DepartmentStatus.ACTIVE),
    DepartmentStatus.INACTIVE: (DepartmentStatus.ACTIVE, DepartmentStatus.CASCADED_INACTIVE),
}


def create_department(
    *,
    code: str,
    name: str,
    parent: Department | None = None,
    status: DepartmentStatus = DepartmentStatus.ACTIVE,
) -> Department:
    """Create a department in ``status``; no cascade — it has no descendants yet."""
    department = Department(code=code, name=name, parent=parent, status=status)
    try:
        with transaction.atomic():
            _ensure_active_parent(department)
            department.save()
    except ValueError as exc:
        # ``HierarchyMixin._validate_parent`` rejects self / descendant parents.
        raise Conflict(str(exc)) from exc
    return department


def update_department(
    department: Department,
    *,
    name: str | None = None,
    parent: Department | None | _Unset = UNSET,
    status: DepartmentStatus | None = None,
) -> Department:
    """Update the editable fields of ``department``; omitted ones stay unchanged.

    ``code`` is the primary key and the ``path`` prefix, so it is not editable.
    ``status`` is the domain value; the API's ``is_active`` is translated by the
    serializer.
    """
    try:
        with transaction.atomic():
            if name is not None:
                department.name = name
            if parent is not UNSET:
                department.parent = parent
            if status is not None:
                department.status = status
            _ensure_active_parent(department)
            department.save()
            if status is not None:
                _cascade_status(department)
    except ValueError as exc:
        # ``HierarchyMixin._validate_parent`` rejects self / descendant parents.
        raise Conflict(str(exc)) from exc
    return department


def _ensure_active_parent(department: Department) -> None:
    if not department.is_active or department.parent_id is None:
        return
    # Authoritative read: a cached ``parent`` may predate a cascade in this
    # transaction (e.g. the parent was just deactivated).
    parent_status = (
        Department.objects.filter(pk=department.parent_id).values_list("status", flat=True).first()
    )
    if parent_status != DepartmentStatus.ACTIVE:
        raise Conflict(_("A department cannot be active under an inactive parent."))


def _cascade_status(department: Department) -> None:
    cascade = _CASCADE.get(department.status)
    if cascade is None:
        return
    source_status, target_status = cascade
    (
        Department.objects.filter(path__startswith=department.path)
        .exclude(pk=department.pk)
        .filter(status=source_status)
        .update(status=target_status)
    )
