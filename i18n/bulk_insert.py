from django.utils.translation import gettext_lazy as _

BULK_INSERT_MESSAGES = (
    _("Duplicate value in batch."),
    _("The fields {field_names} must form a unique set within the batch."),
    _("Duplicate temp_code in batch."),
    _("temp_code must not use the model PrefixedSequenceField prefix."),
    _("A node cannot be its own parent."),
    _("Parent chain forms a cycle within the batch."),
)
