from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from extensions import models

class SystemSetting(models.Model):
    """Key-value system configuration (dbml: config)."""

    key = models.CharField(max_length=50, primary_key=True)
    value = models.CharField(max_length=150)

    class Meta:
        abstract = True
        db_table = "app_system_setting"


class EntityMutationEvent(models.Model):
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.CharField(max_length=64)
    content_object = GenericForeignKey("content_type", "object_id")
    old_values = models.JSONField(null=True)
    new_values = models.JSONField(null=True)
    action = models.CharField(max_length=50)
    performed_by = models.CharField(max_length=64)
    performed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True
        db_table = "app_entity_mutation_event"
