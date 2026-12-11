from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID

from rest_framework.exceptions import ValidationError

from django.core.exceptions import ValidationError as DjangoValidationError
from extensions.serializers import Serializer

BulkValidateFn = Callable[[Serializer, list], None]
BulkErrorList = list[dict[str, list[str]]]

DEFAULT_TEMP_CODE_FIELD = "temp_code"
DEFAULT_PARENT_FIELD = "parent"
DEFAULT_PARENT_TEMP_FIELD = "parent_temp_code"


def empty_bulk_errors(items: list) -> BulkErrorList:
    return [{} for _ in items]


def raise_bulk_errors(errors: BulkErrorList) -> None:
    if any(errors):
        raise ValidationError(errors)


def run_bulk_validate(child: Serializer, items: list, validate: BulkValidateFn) -> None:
    try:
        validate(child, items)
    except DjangoValidationError as exc:
        detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        raise ValidationError(detail=detail) from exc


def normalize_bulk_key(value: Any) -> str:
    if isinstance(value, UUID):
        return str(value)
    return str(value)
