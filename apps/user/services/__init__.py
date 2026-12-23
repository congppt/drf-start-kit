"""User application services, split by use case.

``admin`` holds the staff-facing create/full-update use cases; ``profile`` holds
the self-service subset. They are separate modules so a privileged field has no
path into the self-service use case.
"""

from .admin import create_user, update_user
from .bootstrap import ensure_root_user
from .password import change_own_password, change_password
from .profile import update_own_profile

__all__ = [
    "change_own_password",
    "change_password",
    "create_user",
    "ensure_root_user",
    "update_own_profile",
    "update_user",
]
