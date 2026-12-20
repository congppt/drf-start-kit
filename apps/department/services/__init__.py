"""Department application services."""

from .bootstrap import ensure_root_department
from .department import UNSET, create_department, update_department

__all__ = [
    "UNSET",
    "create_department",
    "ensure_root_department",
    "update_department",
]
