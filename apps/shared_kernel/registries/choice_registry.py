from __future__ import annotations

from typing import TYPE_CHECKING

from django.core.exceptions import ImproperlyConfigured

if TYPE_CHECKING:
    from extensions import models

# Enum options served in one payload by `GET /api/choices/`.
_registry: dict[str, type[models.Choices]] = {}


def register_choices(*choice_types: type[models.Choices]) -> None:
    """
    Register enums for `GET /api/choices/`, from an app's `AppConfig.ready`.

    The key is the enum name in camelCase (`DepartmentType` → `departmentType`,
    the FE `ChoiceKey`). Only whole enums belong here: a subset a form may pick
    is a business rule and gets its own endpoint (e.g. `departments/type-options/`).
    """
    from extensions import models  # import in type checking block can only be used for type hints

    for choice_type in choice_types:
        key = choice_type.__name__[0].lower() + choice_type.__name__[1:]
        if key in _registry and _registry[key] is not choice_type:
            raise ImproperlyConfigured(f"Choice key `{key}` is registered twice.")
        if not issubclass(choice_type, models.Choices):
            raise ImproperlyConfigured(f"Choice `{choice_type}` is not a Django Choices enum.")
        _registry[key] = choice_type


def registered_choices() -> dict[str, list[models.Choices]]:
    return {key: list(enum) for key, enum in _registry.items()}
