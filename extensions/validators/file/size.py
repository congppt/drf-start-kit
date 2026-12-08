from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible
from django.utils.translation import gettext_lazy as _


class _UnsetMaxSizeType:
    def __repr__(self):
        return "UNSET_MAX_SIZE"


UNSET_MAX_SIZE = _UnsetMaxSizeType()


@deconstructible
class FileSizeValidator:
    message = _("The selected file is invalid.")
    min_message = _("The selected file is invalid.")
    max_message = _("The selected file is too large.")

    def __init__(self, min_size: int = 1, max_size: int | None = UNSET_MAX_SIZE):
        self.min_size = min_size
        self.max_size = max_size

    def _effective_max_size(self) -> int | None:
        if self.max_size is UNSET_MAX_SIZE:
            return settings.FILE_UPLOAD_MAX_MEMORY_SIZE
        return self.max_size

    def __call__(self, value: int):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValidationError(_("The selected file is invalid."), code="invalid")

        if value < self.min_size:
            raise ValidationError(
                self.min_message,
                code="min_value",
                params={"min_size": self.min_size, "value": value},
            )

        max_size = self._effective_max_size()
        if max_size is not None and value > max_size:
            raise ValidationError(
                self.max_message,
                code="max_value",
                params={"max_size": max_size, "value": value},
            )

    def deconstruct(self):
        kwargs = {}
        if self.min_size != 1:
            kwargs["min_size"] = self.min_size
        if self.max_size is not UNSET_MAX_SIZE:
            kwargs["max_size"] = self.max_size
        return (
            "extensions.validators.file.size.FileSizeValidator",
            [],
            kwargs,
        )

    def __eq__(self, other):
        return (
            isinstance(other, FileSizeValidator) and self.min_size == other.min_size and self.max_size == other.max_size
        )
