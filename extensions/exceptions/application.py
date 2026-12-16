"""Application-layer errors for services / features / use cases.

No Django REST framework imports — keep the application layer clean.
No HTTP ``status_code`` here: register status via
:func:`extensions.exceptions.handler.register_problem` in ``AppConfig.ready``
(defaults for Conflict/Forbidden/NotFound are seeded in that module).
"""

from __future__ import annotations

from typing import Any, ClassVar


class ApplicationError(Exception):
    """Base error raised from services/features.

    Subclass in the business app::

        class OutOfStock(Conflict):
            type_slug = "out-of-stock"
            title = "Out of stock"

        raise OutOfStock("Only 2 left", errors={"quantity": ["Exceeds stock"]})

    Or :func:`application_error_class` +
    :func:`extensions.exceptions.handler.register_problem`.
    """

    type_slug: ClassVar[str] = "about:blank"
    title: ClassVar[str] = "Error"

    def __init__(self, detail: Any | None = None, *, errors: Any | None = None):
        self.detail = self.title if detail is None else detail
        self.errors = errors
        super().__init__(self.detail)


_APPLICATION_ERROR_CACHE: dict[str, type[ApplicationError]] = {}


def application_error_class(slug: str, title: str) -> type[ApplicationError]:
    """Build (and cache) an ``ApplicationError`` subclass for a business module.

    Does not set HTTP status — call
    :func:`extensions.exceptions.handler.register_problem` from app wiring,
    or subclass :class:`Conflict` / :class:`Forbidden`.
    """
    cached = _APPLICATION_ERROR_CACHE.get(slug)
    if cached is not None:
        return cached

    type_name = "".join(part.capitalize() for part in slug.split("-")) or "ApplicationError"
    error_type = type(
        type_name,
        (ApplicationError,),
        {
            "type_slug": slug,
            "title": title,
        },
    )
    _APPLICATION_ERROR_CACHE[slug] = error_type
    return error_type


class Conflict(ApplicationError):
    """Semantic conflict. Default HTTP 409 via handler registry."""

    type_slug = "conflict"
    title = "Conflict"


class Forbidden(ApplicationError):
    """Action denied on an entity the actor may already see.

    Visibility stays queryset-scoped → HTTP 404. Workflow deny → HTTP 403.
    """

    type_slug = "forbidden"
    title = "Forbidden"


class NotFound(ApplicationError):
    """Lookup miss inside a feature/service (avoid leaking ``DoesNotExist`` as 500)."""

    type_slug = "not-found"
    title = "Not Found"
