"""
Serializers for both upload flows and for linking uploaded files to records.

Both flows create a pending ``FileAsset`` and answer with the same fields:

* presigned: ``FilePresignedUploadSerializer`` takes the file's name and size,
  and adds ``upload_url`` for the client to PUT the file to MinIO;
* through the API: ``FileServerUploadSerializer`` takes the file itself.

The client then sends ``file_id`` to a record endpoint, whose
``FileAssetInputSerializer`` / ``FileAttachmentInputSerializer`` checks it.
Set the same ``is_public`` and ``allowed_file_types`` on the upload serializer
and on the input serializer of an endpoint.
"""

import mimetypes
from collections.abc import Sequence

from django.utils.translation import gettext_lazy as _
from extensions import serializers, validators
from extensions.audit.context import require_actor
from extensions.exceptions.presentation import ValidationError
from integrations.minio import minio

from . import models, services

_FILE_NAME_MAX_LENGTH = models.FileAsset._meta.get_field("name").max_length


class FilePolicyMixin:
    """
    Which files an endpoint accepts, shared by its upload and input serializers.

    ``allowed_file_types`` set to ``None`` accepts any type. Validators raise
    Django ``ValidationError``, which DRF reports on the field being validated.
    """

    is_public: bool = False
    allowed_file_types: Sequence[validators.FileType] | None = None

    def check_file(self, value) -> None:
        """
        Check a file name, or an uploaded file, against the policy.

        For an uploaded file the content is checked too (see ``FileTypeValidator``).
        """
        if self.allowed_file_types is not None:
            validators.FileTypeValidator(self.allowed_file_types, max_length=_FILE_NAME_MAX_LENGTH)(value)
        else:
            name = value if isinstance(value, str) else value.name
            validators.FileNameValidator(max_length=_FILE_NAME_MAX_LENGTH)(name)


# Upload: request ---------------------------------------------------------------------------------------------------


class FileUploadSerializer(FilePolicyMixin, serializers.Serializer):
    """
    Base of both upload flows: the response fields they share.

    ``expires_at`` is when the file is deleted if no record has linked it yet.
    """

    file_id = serializers.UUIDField(read_only=True)
    name = serializers.CharField(read_only=True)
    content_type = serializers.CharField(read_only=True)
    size = serializers.IntegerField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True)

    def get_result(self, asset: models.FileAsset) -> dict:
        return {
            "file_id": asset.id,
            "name": asset.name,
            "content_type": asset.content_type,
            "size": asset.size,
            "expires_at": services.get_upload_expires_at(asset),
        }


class FilePresignedUploadSerializer(FileUploadSerializer):
    """
    Request a presigned upload URL; the client PUTs the file there.

    The server never sees the content, so only the extension is checked here.
    The client must send the returned ``content_type`` as its ``Content-Type``.
    """

    file_name = serializers.CharField(write_only=True)
    file_size = serializers.IntegerField(write_only=True, validators=[validators.FileSizeValidator()])

    upload_url = serializers.CharField(read_only=True)

    def validate_file_name(self, value: str):
        self.check_file(value)
        return value

    def create(self, validated_data: dict):
        performed_by = validated_data.pop("performed_by", None) or require_actor()
        asset, url = services.request_presigned_upload(
            validated_data["file_name"],
            validated_data["file_size"],
            owner=performed_by.username,
            is_public=self.is_public,
        )
        return {**self.get_result(asset), "upload_url": url}


class FileServerUploadSerializer(FileUploadSerializer):
    """
    Upload the file through the API (multipart ``file``).

    With ``allowed_file_types`` set, the content must match its extension, and
    the stored content type comes from that extension, not the client header.
    """

    file = serializers.FileField(write_only=True)

    def validate_file(self, value):
        validators.FileSizeValidator()(value.size)
        self.check_file(value)
        return value

    def create(self, validated_data: dict):
        performed_by = validated_data.pop("performed_by", None) or require_actor()
        file = validated_data["file"]
        content_type = None
        if self.allowed_file_types is not None:
            content_type, _ = mimetypes.guess_type(file.name)
        asset = services.upload_asset(
            file,
            owner=performed_by.username,
            is_public=self.is_public,
            content_type=content_type,
        )
        return self.get_result(asset)


class DocumentPresignedUploadSerializer(FilePresignedUploadSerializer):
    allowed_file_types = validators.DOCUMENT_FILE_TYPES


class DocumentServerUploadSerializer(FileServerUploadSerializer):
    allowed_file_types = validators.DOCUMENT_FILE_TYPES


# Upload: linking to a record ---------------------------------------------------------------------------------------


class FileAssetInputSerializer(FilePolicyMixin, serializers.Serializer):
    """
    Validate a previously uploaded ``FileAsset``, from either flow.

    Checks ownership, the endpoint's policy, and the MinIO object. Binding the
    file to a record stays with the caller.
    """

    file = serializers.PrimaryKeyRelatedField(queryset=models.FileAsset.objects.all(), write_only=True)

    def validate_file(self, value: models.FileAsset):
        request = self.context["request"]
        if value.owner != request.user.username or value.is_public != self.is_public:
            raise ValidationError(_("Please choose a file that you uploaded."))
        self.check_file(value.name)

        file_stat = minio.stat(value.id, is_public=self.is_public)
        if not file_stat:
            raise ValidationError(_("We could not find the uploaded file."))
        if file_stat.size != value.size:
            raise ValidationError(_("The uploaded file is invalid. Please upload it again."))
        if file_stat.content_type != value.content_type:
            raise ValidationError(_("This file type is not supported. Please upload another file."))
        return value


class FileAttachmentInputSerializer(FileAssetInputSerializer):
    """
    Attach a previously uploaded ``FileAsset`` to a model instance.

    Rejects a file that is already attached to another record or field.
    """

    attachment_field_name: str | None = None

    def validate_file(self, value: models.FileAsset):
        assert self.attachment_field_name
        attachment: models.FileAttachment = value.attachments.select_related("content_type").first()
        if attachment and (
            attachment.content_object != self.instance or attachment.field_name != self.attachment_field_name
        ):
            raise ValidationError(_("This file is already attached to another record."))
        return super().validate_file(value)


class FileAttachmentUpdateSerializerMixin:
    def get_attachment_input_serializer(
        self,
        field_name: str,
        is_public: bool = False,
        allowed_file_types: Sequence[validators.FileType] | None = None,
    ) -> FileAttachmentInputSerializer:
        serializer = FileAttachmentInputSerializer(instance=self.instance, context=self.context)
        serializer.attachment_field_name = field_name
        serializer.is_public = is_public
        serializer.allowed_file_types = allowed_file_types
        return serializer

    def link_attachment(
        self,
        instance: models.FileAttachmentMixin,
        field_name: str,
        unique: bool,
        files: Sequence[models.FileAsset],
    ) -> None:
        if unique:
            assert len(files) == 1
        services.link_files(instance, field_name, files, replace=unique)


# Output ------------------------------------------------------------------------------------------------------------


class FileAssetSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()

    class Meta:
        model = models.FileAsset
        fields = ["id", "name", "content_type", "size", "owner", "created_at", "url"]

    def get_url(self, obj: models.FileAsset) -> str | None:
        if obj.status != models.UploadStatus.READY:
            return None
        return services.get_asset_url(obj)


class FileAttachmentSerializer(serializers.ModelSerializer):
    file = FileAssetSerializer()

    class Meta:
        model = models.FileAttachment
        fields = ["id", "field_name", "file"]
