"""Helpers shared by this app's service use cases."""

import logging
from collections.abc import Iterable, Mapping
from typing import Any

from django.db import IntegrityError
from django.utils.translation import gettext_lazy as _
from extensions.exceptions.application import Conflict

logger = logging.getLogger(__name__)


def apply_fields(instance: Any, validated_data: Mapping[str, Any], fields: Iterable[str]) -> list[str]:
    """Copy every field present in ``validated_data`` onto ``instance``.

    An absent key leaves the attribute untouched, which is what separates a
    ``PATCH`` that omits a field from one that clears it. Returns the names
    written, so the caller can pass them to ``save(update_fields=...)`` and skip
    the write when nothing changed.
    """
    changed: list[str] = []
    for name in fields:
        if name in validated_data:
            setattr(instance, name, validated_data[name])
            changed.append(name)
    return changed


def integrity_conflict(exc: IntegrityError) -> Conflict:
    """Translate a database integrity failure into an application ``Conflict``."""
    diag = getattr(exc.__cause__, "diag", None)
    constraint_name = getattr(diag, "constraint_name", None)
    logger.warning(
        "Database integrity conflict in user service",
        extra={"constraint_name": constraint_name},
    )
    return Conflict(_("A database conflict occurred."))
