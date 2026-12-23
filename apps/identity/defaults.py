"""Default seed values for identity bootstrap (post_migrate ensure).

`permissions` entries are `app_label.codename` strings resolved against installed
apps at migrate time. A codename whose app is not installed is skipped with a
warning, so an optional app can be removed without editing this module — the
group simply stops granting permissions that no longer exist.

Group ``pk`` values are fixed across environments so callers can map ``MEMBER_GROUP_NAME``
(and other names) to an id without querying ``Group``.
"""

from typing import NamedTuple

MEMBER_GROUP_NAME = "MEMBER"
ADMIN_GROUP_NAME = "ADMIN"

_MEMBER_PERMISSIONS: frozenset[str] = frozenset()

_ADMIN_PERMISSIONS: frozenset[str] = _MEMBER_PERMISSIONS | frozenset(
    {
        # user app
        "user.view_user",
        "user.change_user",
        "user.delete_user",
        # department app
        "department.view_department",
        "department.change_department",
        "department.delete_department",
    }
)


class DefaultGroupSpec(NamedTuple):
    pk: int
    permissions: frozenset[str]


DEFAULT_GROUPS: dict[str, DefaultGroupSpec] = {
    MEMBER_GROUP_NAME: DefaultGroupSpec(1, _MEMBER_PERMISSIONS),
    ADMIN_GROUP_NAME: DefaultGroupSpec(2, _ADMIN_PERMISSIONS),
}


def default_group_pk(name: str) -> int:
    return DEFAULT_GROUPS[name].pk
