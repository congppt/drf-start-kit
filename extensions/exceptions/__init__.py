"""Shared application errors for business modules.

Use from services/features::

    from extensions.exceptions import ApplicationError, Conflict, Forbidden, NotFound

Wire problem fields in ``AppConfig.ready``::

    from extensions.exceptions import application_error_class, register_problem

Handler / registry live in :mod:`extensions.exceptions.handler` — settings points
at ``extensions.exceptions.handler.exception_handler``.
"""

from .application import ApplicationError, Conflict, Forbidden, NotFound, application_error_class
from .handler import register_problem

__all__ = [
    "ApplicationError",
    "Conflict",
    "Forbidden",
    "NotFound",
    "application_error_class",
    "register_problem",
]
