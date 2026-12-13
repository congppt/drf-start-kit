from django.utils.translation import gettext_lazy as _

HIERARCHY_MESSAGES = (
    _("Duplicate virtual_id in batch."),
    _("virtual_id must not use the model PrefixedSequenceField prefix."),
    _("A node cannot be its own parent."),
    _("Parent must appear before its children in the batch."),
)
