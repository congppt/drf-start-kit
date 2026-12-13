from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any
from uuid import UUID

from rest_framework.exceptions import ValidationError
from rest_framework.settings import api_settings

from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.translation import gettext as _
from extensions.serializers import Serializer

BulkValidateFn = Callable[[Serializer, list], None]
BulkErrorList = list[dict[str, list[str]]]


def empty_bulk_errors(items: list) -> BulkErrorList:
    return [{} for _ in items]


def flag_non_mapping_item_errors(items: list, errors: BulkErrorList) -> None:
    """Flag ListSerializer-shaped errors for any non-mapping list item."""
    for index, item in enumerate(items):
        if isinstance(item, Mapping):
            continue
        message = _("Invalid data. Expected a dictionary, but got {datatype}.").format(
            datatype=type(item).__name__
        )
        errors[index].setdefault(api_settings.NON_FIELD_ERRORS_KEY, []).append(message)


def raise_bulk_errors(errors: BulkErrorList) -> None:
    if any(errors):
        raise ValidationError(errors)


def run_bulk_validate(child: Serializer, items: list, validate: BulkValidateFn) -> None:
    try:
        validate(child, items)
    except DjangoValidationError as exc:
        detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        raise ValidationError(detail=detail) from exc


def none_if_blank(value: Any) -> Any:
    """Map ``\"\"`` → ``None`` so callers only test ``is None``."""
    return None if value == "" else value


def normalize_bulk_key(value: Any) -> str:
    if isinstance(value, UUID):
        return str(value)
    return str(value)
