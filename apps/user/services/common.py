"""Helpers shared by this app's service use cases."""

import logging
from collections.abc import Iterable
from typing import Any

from django.db import IntegrityError
from django.utils.translation import gettext_lazy as _
from extensions.exceptions.application import Conflict
from utils.sentinel import UNSET

logger = logging.getLogger(__name__)


def apply_fields(instance: Any, command: Any, fields: Iterable[str]) -> list[str]:
    """Copy every non-``UNSET`` field of ``command`` onto ``instance``.

    Returns the names written, so the caller can pass them to
    ``save(update_fields=...)`` and skip the write when nothing changed.
    """
    changed: list[str] = []
    for name in fields:
        value = getattr(command, name)
        if value is not UNSET:
            setattr(instance, name, value)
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
