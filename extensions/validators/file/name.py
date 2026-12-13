from typing import override

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.utils.deconstruct import deconstructible
from django.utils.translation import gettext_lazy as _


@deconstructible
class FileNameValidator(RegexValidator):
    """
    Validate a file name: no path or reserved characters, and not too long.

    Any extension is accepted; use ``FileTypeValidator`` to restrict the type.
    """

    message = _("The selected file is invalid.")
    regex = r'^[^/\\?%*:|"<>\x00]+$'

    def __init__(self, *, max_length: int = 255):
        super().__init__()
        self.max_length = max_length

    @override
    def __call__(self, value: str):
        if not isinstance(value, str) or len(value) > self.max_length:
            raise ValidationError(self.message, code=self.code, params={"value": value})
        super().__call__(value)

    @override
    def __eq__(self, other):
        return isinstance(other, FileNameValidator) and super().__eq__(other) and self.max_length == other.max_length
