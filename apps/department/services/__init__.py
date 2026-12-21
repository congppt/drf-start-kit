"""Department application services."""

from .bootstrap import ensure_root_department
from .department import create_department, update_department

__all__ = [
    "create_department",
    "ensure_root_department",
    "update_department",
]
