"""Default seed values for identity bootstrap (post_migrate ensure).

`permissions` entries are `app_label.codename` strings resolved against installed
apps at migrate time. A missing codename raises ``DoesNotExist`` when permissions
are resolved.
"""

MEMBER_GROUP_NAME = "MEMBER"
ADMIN_GROUP_NAME = "ADMIN"

_MEMBER_PERMISSIONS: frozenset[str] = frozenset()

_ADMIN_PERMISSIONS: frozenset[str] = _MEMBER_PERMISSIONS | frozenset(
    {
        "user.view_user",
        "user.add_user",
        "user.change_user",
        "user.delete_user",
    }
)

# Stable sort order `(pk_hint, name)`; pk_hint is for documentation / fixtures only.
DEFAULT_GROUPS: dict[tuple[int, str], frozenset[str]] = {
    (1, MEMBER_GROUP_NAME): _MEMBER_PERMISSIONS,
    (2, ADMIN_GROUP_NAME): _ADMIN_PERMISSIONS,
}