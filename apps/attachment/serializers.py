"""
Serializers for both upload flows and shared file-type policy.

Both flows create a pending ``FileAsset`` and answer with that asset (plus
``upload_url`` for client upload):

* client: ``FileClientUploadSerializer`` takes ``name`` and ``size``;
* through the API: ``FileServerUploadSerializer`` takes the file itself.

App modules set ``allowed_file_types`` / ``is_public`` on upload serializers and
on record serializers that link assets (via ``FilePolicyMixin``). ``None`` means
policy was not configured (``ImproperlyConfigured``); pass ``()`` to accept any
type. File-type checks stay in presentation (``ValidationError``); actor,
visibility, and storage checks (direct upload) run in ``save_assets``.
"""

from collections.abc import Sequence

from django.core.exceptions import ImproperlyConfigured
from extensions import serializers, validators
from extensions.audit.context import require_actor

from . import models, services


class FilePolicyMixin:
    """
    Upload / link file-type policy for presentation serializers.

    Subclasses must set ``allowed_file_types``. Use ``()`` to accept any type.
    """

    is_public: bool = False
    allowed_file_types: Sequence[validators.FileType] | None = None

    def check_file(self, value) -> None:
        """Check file type policy (extension / content). Name length is not owned here."""
        if self.allowed_file_types is None:
            raise ImproperlyConfigured(
                f"{type(self).__name__}.allowed_file_types is not configured; "
                "set a sequence of FileType, or () to accept any type"
            )
        if self.allowed_file_types:
            validators.FileTypeValidator(self.allowed_file_types)(value)


class FileAssetSerializer(serializers.ModelSerializer):
    """
    ``FileAsset`` representation.

    ``name`` / ``size`` stay writable so upload subclasses can reuse them.
    ``name`` length is enforced by the model field on client upload; server
    upload validates the uploaded file's name separately.
    """

    url = serializers.SerializerMethodField()

    class Meta:
        model = models.FileAsset
        exclude = ["status", "is_public", "path"]
        read_only_fields = ["id", "content_type", "created_by", "created_at"]

    def get_url(self, obj: models.FileAsset) -> str | None:
        if obj.status != models.UploadStatus.READY:
            return None
        return services.get_asset_download_url(obj)


class FileClientUploadSerializer(FilePolicyMixin, FileAssetSerializer):
    """
    Request a client-upload URL; the client PUTs the file straight to storage.

    Input uses the same ``name`` / ``size`` fields as the asset response.
    The server never sees the content, so only the extension is checked here.
    The client must send the returned ``content_type`` as its ``Content-Type``.
    Response is the asset object plus ``upload_url``.
    """

    size = serializers.IntegerField(validators=[validators.FileSizeValidator()])
    upload_url = serializers.SerializerMethodField()

    def validate_name(self, value: str):
        self.check_file(value)
        return value

    def get_upload_url(self, obj: models.FileAsset) -> str:
        return self._upload_url

    def create(self, validated_data: dict):
        performed_by = validated_data.pop("performed_by", None) or require_actor()
        asset, url = services.request_client_upload(
            validated_data["name"],
            validated_data["size"],
            is_public=self.is_public,
            performed_by=performed_by,
        )
        self._upload_url = url
        return asset


class FileServerUploadSerializer(FilePolicyMixin, FileAssetSerializer):
    """
    Upload the file through the API (multipart ``file``).

    With a non-empty ``allowed_file_types``, the content must match its extension,
    and the stored content type comes from that extension, not the client header.
    """

    file = serializers.FileField(write_only=True)

    def validate_file(self, value):
        validators.FileSizeValidator()(value.size)
        validators.FileNameValidator(max_length=models.FileAsset._meta.get_field("name").max_length)(value.name)
        self.check_file(value)
        return value

    def create(self, validated_data: dict):
        performed_by = validated_data.pop("performed_by", None) or require_actor()
        return services.upload_asset(
            validated_data["file"],
            is_public=self.is_public,
            performed_by=performed_by,
        )


class DocumentClientUploadSerializer(FileClientUploadSerializer):
    allowed_file_types = validators.DOCUMENT_FILE_TYPES


class DocumentServerUploadSerializer(FileServerUploadSerializer):
    allowed_file_types = validators.DOCUMENT_FILE_TYPES
