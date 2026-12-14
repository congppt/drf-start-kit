from django.utils.translation import gettext_lazy as _

BULK_INSERT_MESSAGES = (
    _("Duplicate value in batch."),
    _("The fields {field_names} must form a unique set within the batch."),
    _("Duplicate virtual_id in batch."),
    _("virtual_id must not use the model PrefixedSequenceField prefix."),
    _("Parent must appear before its children in the batch."),
)
