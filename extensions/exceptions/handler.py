"""DRF exception handler → RFC 9457 Problem Details.

Owns: registry (``register_problem``), ``ProblemDetail``, validation ``errors``
normalization, and the ``EXCEPTION_HANDLER`` entrypoint.

Settings: ``extensions.exceptions.handler.exception_handler``.
Do not replace that path from business apps.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any, NamedTuple

from rest_framework import status
from rest_framework.exceptions import (
    APIException,
    AuthenticationFailed,
    ErrorDetail,
    MethodNotAllowed,
    NotAuthenticated,
    ParseError,
    PermissionDenied,
    Throttled,
    ValidationError,
)
from rest_framework.exceptions import (
    NotFound as DrfNotFound,
)
from rest_framework.response import Response
from rest_framework.settings import api_settings

from django.core.exceptions import (
    ObjectDoesNotExist,
    SuspiciousOperation,
)
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.db import DataError, IntegrityError
from django.db.models.deletion import ProtectedError, RestrictedError
from django.http import Http404
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from .application import ApplicationError, Conflict, Forbidden, NotFound

PROBLEM_MEDIA_TYPE = "application/problem+json"
_PROBLEM_TYPE_PREFIX = "/problems/"
DEFAULT_APPLICATION_STATUS = int(HTTPStatus.BAD_REQUEST)
_FORBIDDEN_REGISTRY_TYPES: frozenset[type[BaseException]] = frozenset(
    {BaseException, Exception}
)


class ProblemType(NamedTuple):
    slug: str
    title: str


@dataclass(frozen=True, slots=True)
class ProblemMapping:
    status: int
    type_slug: str | None = None
    title: str | None = None


_MAPPINGS: dict[type[BaseException], ProblemMapping] = {}


def register_problem(
    error_type: type[BaseException],
    /,
    *,
    status: int,
    type_slug: str | None = None,
    title: str | None = None,
) -> None:
    """Register problem fields for an exception type (AppConfig.ready)."""
    if error_type in _FORBIDDEN_REGISTRY_TYPES:
        raise TypeError(
            f"refusing to register {error_type.__name__} — would match every exception"
        )
    mapping = ProblemMapping(int(status), type_slug, title)
    existing = _MAPPINGS.get(error_type)
    if existing is not None:
        if existing == mapping:
            return
        raise ValueError(
            f"Already registered {error_type.__name__} → {existing!r}; "
            f"refusing {mapping!r}"
        )
    _MAPPINGS[error_type] = mapping


def problem_mapping_for(exc: BaseException) -> ProblemMapping | None:
    for cls in type(exc).mro():
        if cls in _FORBIDDEN_REGISTRY_TYPES:
            break
        mapped = _MAPPINGS.get(cls)
        if mapped is not None:
            return mapped
    return None


def _problem_type_uri(slug: str) -> str:
    if slug == "about:blank":
        return "about:blank"
    return f"{_PROBLEM_TYPE_PREFIX}{slug}"


def _identity_for_status(status_code: int) -> ProblemType:
    identity = _STATUS_PROBLEMS.get(status_code)
    if identity is not None:
        return identity
    try:
        title = HTTPStatus(status_code).phrase
    except ValueError:
        title = "Error"
    return ProblemType("about:blank", title)


def _identity_from_mapping(mapped: ProblemMapping) -> ProblemType:
    if mapped.type_slug is not None and mapped.title is not None:
        return ProblemType(mapped.type_slug, mapped.title)
    fallback = _identity_for_status(mapped.status)
    return ProblemType(
        mapped.type_slug if mapped.type_slug is not None else fallback.slug,
        mapped.title if mapped.title is not None else fallback.title,
    )


def _stringify(value: Any) -> Any:
    if isinstance(value, ErrorDetail):
        return str(value)
    if isinstance(value, Mapping):
        return {str(key): _stringify(item) for key, item in value.items()}
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [_stringify(item) for item in value]
    return value


def normalize_validation_errors(detail: Any) -> dict[str, Any] | list[Any]:
    detail = _stringify(detail)
    if isinstance(detail, Mapping):
        return dict(detail)
    if isinstance(detail, list) and all(isinstance(item, Mapping) for item in detail):
        return [dict(item) for item in detail]
    if isinstance(detail, list):
        return {api_settings.NON_FIELD_ERRORS_KEY: [str(item) for item in detail]}
    return {api_settings.NON_FIELD_ERRORS_KEY: [str(detail)]}


def summarize_validation_detail(detail: Any) -> str:
    errors = normalize_validation_errors(detail)
    if isinstance(errors, list):
        failed = sum(1 for item in errors if item)
        if failed == 0:
            return str(_("Validation failed."))
        return str(
            ngettext(
                "%(count)d item failed validation.",
                "%(count)d items failed validation.",
                failed,
            )
            % {"count": failed}
        )
    if len(errors) == 1:
        only = next(iter(errors.values()))
        if isinstance(only, list) and len(only) == 1:
            return str(only[0])
    return str(_("One or more fields failed validation."))


def _body_from_api_exception(
    exc: APIException, *, fallback_title: str
) -> tuple[str, Any | None]:
    if isinstance(exc, ValidationError):
        return summarize_validation_detail(exc.detail), normalize_validation_errors(exc.detail)
    if isinstance(exc.detail, (list, dict)):
        return (
            str(getattr(exc, "default_detail", fallback_title)),
            normalize_validation_errors(exc.detail),
        )
    return str(exc.detail), None


@dataclass(frozen=True, slots=True)
class ProblemDetail:
    type: str
    title: str
    status: int
    detail: str
    instance: str | None = None
    errors: Any | None = None

    def as_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "type": self.type,
            "title": self.title,
            "status": self.status,
            "detail": self.detail,
        }
        if self.errors is not None:
            data["errors"] = self.errors
        if self.instance is not None:
            data["instance"] = self.instance
        return data

    @classmethod
    def from_exception(cls, exc: BaseException, *, request=None) -> ProblemDetail | None:
        instance = request.get_full_path() if request is not None else None

        match exc:
            case Http404():
                return cls.from_exception(DrfNotFound(*exc.args), request=request)
            case DjangoPermissionDenied():
                return cls.from_exception(PermissionDenied(*exc.args), request=request)
            # Fallback safety net only: services should catch expected DB errors and
            # re-raise domain ApplicationError subclasses (with specific messages).
            case ObjectDoesNotExist():
                return cls.from_exception(
                    NotFound(_("The requested resource was not found.")),
                    request=request,
                )
            case ProtectedError() | RestrictedError():
                return cls.from_exception(
                    Conflict(_("This record is referenced by other records and cannot be modified or deleted.")),
                    request=request,
                )
            case IntegrityError():
                return cls.from_exception(
                    Conflict(_("A database conflict occurred.")),
                    request=request,
                )
            case DataError():
                return cls.from_exception(
                    ValidationError(_("Invalid data provided.")),
                    request=request,
                )
            case SuspiciousOperation():
                return cls.from_exception(
                    ParseError(_("Invalid request.")),
                    request=request,
                )
            case ApplicationError():
                errors = (
                    normalize_validation_errors(exc.errors)
                    if exc.errors is not None
                    else None
                )
                mapped = problem_mapping_for(exc)
                return cls(
                    type=_problem_type_uri(exc.type_slug),
                    title=str(_(exc.title)),
                    status=(
                        mapped.status
                        if mapped is not None
                        else DEFAULT_APPLICATION_STATUS
                    ),
                    detail=str(exc.detail),
                    instance=instance,
                    errors=errors,
                )
            case APIException():
                mapped = problem_mapping_for(exc)
                if mapped is not None:
                    identity = _identity_from_mapping(mapped)
                    status_code = mapped.status
                else:
                    status_code = getattr(
                        exc, "status_code", status.HTTP_500_INTERNAL_SERVER_ERROR
                    )
                    identity = _identity_for_status(status_code)
                detail, errors = _body_from_api_exception(
                    exc, fallback_title=identity.title
                )
                return cls(
                    type=_problem_type_uri(identity.slug),
                    title=str(_(identity.title)),
                    status=status_code,
                    detail=detail,
                    instance=instance,
                    errors=errors,
                )
            case Exception():
                mapped = problem_mapping_for(exc)
                if mapped is None:
                    return None
                identity = _identity_from_mapping(mapped)
                return cls(
                    type=_problem_type_uri(identity.slug),
                    title=str(_(identity.title)),
                    status=mapped.status,
                    detail=str(exc),
                    instance=instance,
                )
            case _:
                return None


def _response_headers(exc) -> dict[str, str]:
    headers: dict[str, str] = {}
    auth_header = getattr(exc, "auth_header", None)
    if auth_header:
        headers["WWW-Authenticate"] = auth_header
    wait = getattr(exc, "wait", None)
    if wait is not None:
        headers["Retry-After"] = "%d" % wait
    return headers


def exception_handler(exc, context):
    """Map application + DRF/Django exceptions to an RFC 9457-shaped body."""
    problem = ProblemDetail.from_exception(exc, request=context.get("request"))
    if problem is None:
        return None

    response = Response(
        problem.as_dict(),
        status=problem.status,
        headers=_response_headers(exc),
    )
    response.content_type = PROBLEM_MEDIA_TYPE
    return response


# --- default registry seeds ---

_VALIDATION = ProblemType("validation-error", "Validation Error")
_PARSE = ProblemType("parse-error", "Parse Error")
_AUTH = ProblemType("authentication-required", "Authentication Required")
_PERM = ProblemType("permission-denied", "Permission Denied")
_NOT_FOUND = ProblemType("not-found", "Not Found")
_METHOD = ProblemType("method-not-allowed", "Method Not Allowed")
_NOT_ACCEPTABLE = ProblemType("not-acceptable", "Not Acceptable")
_UNSUPPORTED = ProblemType("unsupported-media-type", "Unsupported Media Type")
_THROTTLED = ProblemType("throttled", "Too Many Requests")

_STATUS_PROBLEMS: dict[int, ProblemType] = {
    status.HTTP_400_BAD_REQUEST: _VALIDATION,
    status.HTTP_401_UNAUTHORIZED: _AUTH,
    status.HTTP_403_FORBIDDEN: _PERM,
    status.HTTP_404_NOT_FOUND: _NOT_FOUND,
    status.HTTP_405_METHOD_NOT_ALLOWED: _METHOD,
    status.HTTP_406_NOT_ACCEPTABLE: _NOT_ACCEPTABLE,
    status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: _UNSUPPORTED,
    status.HTTP_429_TOO_MANY_REQUESTS: _THROTTLED,
}

register_problem(Conflict, status=int(HTTPStatus.CONFLICT))
register_problem(Forbidden, status=int(HTTPStatus.FORBIDDEN))
register_problem(NotFound, status=int(HTTPStatus.NOT_FOUND))

for _exc_type, _identity in (
    (ValidationError, _VALIDATION),
    (ParseError, _PARSE),
    (AuthenticationFailed, _AUTH),
    (NotAuthenticated, _AUTH),
    (PermissionDenied, _PERM),
    (DrfNotFound, _NOT_FOUND),
    (MethodNotAllowed, _METHOD),
    (Throttled, _THROTTLED),
):
    register_problem(
        _exc_type,
        status=int(_exc_type.status_code),
        type_slug=_identity.slug,
        title=_identity.title,
    )
del _exc_type, _identity
