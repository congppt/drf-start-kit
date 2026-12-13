from typing import override

from rest_framework.permissions import BasePermission as _BasePermission

__CACHE: dict[str, type[_BasePermission]] = {}


def permissions_class(*perms: str) -> type[_BasePermission]:
    class_name = f"RequiredPermissions{hash(perms)}"
    if class_name in __CACHE:
        return __CACHE[class_name]

    class RequiredPermissions(_BasePermission):
        @override
        def has_permission(self, request, view):
            return bool(request.user and request.user.has_perms(perms))

    __CACHE[class_name] = RequiredPermissions
    return RequiredPermissions
