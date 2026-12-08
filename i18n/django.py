"""Django core/auth messages whose Vietnamese catalog is missing or stale."""
from django.utils.translation import gettext_lazy as _, ngettext_lazy

DJANGO_MESSAGE_OVERRIDES = (
    ngettext_lazy("This password is too short. It must contain at least %d character.", "This password is too short. It must contain at least %d characters.", 1),
    _("Null characters are not allowed."),
    _("Enter a valid domain name."),
    _("Ensure this value is a multiple of step size %(limit_value)s."),
    _("Ensure this value is a multiple of step size %(limit_value)s, starting from %(offset)s, e.g. %(offset)s, %(valid_value1)s, %(valid_value2)s, and so on."),
)
