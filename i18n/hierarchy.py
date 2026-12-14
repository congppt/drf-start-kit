from django.utils.translation import gettext_lazy as _

HIERARCHY_MESSAGES = (
    _("A node cannot be its own parent."),
    _("A node cannot be moved under its own descendant."),
)
