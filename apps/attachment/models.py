import uuid

from django.contrib.contenttypes.fields import GenericForeignKey, GenericRelation
from django.contrib.contenttypes.models import ContentType
from django.utils.translation import gettext_lazy as _
from extensions import models


def _new_asset_id() -> str:
    return str(uuid.uuid4())


class UploadStatus(models.TextChoices):
    PENDING = "pending", _("Pending")
    READY = "ready", _("Ready")


class FileAsset(models.Model):
    id = models.CharField(primary_key=True, max_length=36, default=_new_asset_id, editable=False)
    path = models.CharField(max_length=255, unique=True, editable=False)
    name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=255)
    size = models.PositiveBigIntegerField()
    is_public = models.BooleanField(default=False)
    created_by = models.CharField(max_length=150)
    status = models.CharField(max_length=10, choices=UploadStatus.choices, default=UploadStatus.PENDING, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "app_file_asset"


class FileAttachment(models.Model):
    file = models.ForeignKey(FileAsset, on_delete=models.CASCADE, related_name="attachments")
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.CharField(max_length=64)
    content_object = GenericForeignKey("content_type", "object_id")
    field_name = models.CharField(max_length=50)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "app_file_attachment"


class FileAttachmentMixin(models.Model):
    attachments = GenericRelation(FileAttachment)

    class Meta:
        abstract = True
