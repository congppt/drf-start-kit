"""django-filter ships no Vietnamese catalog."""
from django.utils.translation import gettext_lazy as _

DJANGO_FILTERS_MESSAGE_OVERRIDES = (
    _("Select a lookup."),
    _("Range query expects two values."),
)
