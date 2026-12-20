"""Department bootstrap: the ``ROOT`` organization unit."""

from ..models import Department

ROOT_CODE = "ROOT"


def ensure_root_department() -> Department:
    """Create ``ROOT`` on first migrate; an existing row is left untouched."""
    department, _created = Department.objects.get_or_create(
        pk=ROOT_CODE,
        defaults={"name": ROOT_CODE},
    )
    return department
