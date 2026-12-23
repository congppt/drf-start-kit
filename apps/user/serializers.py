from apps.attachment.models import FileAsset, UploadStatus
from apps.attachment.serializers import FileClientUploadSerializer, FilePolicyMixin
from apps.attachment.services import get_asset_download_url
from apps.identity.models import Group
from apps.identity.serializers import PermissionSerializer
from django.contrib.auth import password_validation
from django.utils.translation import gettext_lazy as _
from extensions import serializers, validators
from extensions.exceptions.presentation import ValidationError

from . import services
from .models import User

AVATAR_IS_PUBLIC = User.AVATAR_IS_PUBLIC
AVATAR_FILE_TYPES = (validators.IMAGE,)


class UserPreferencesSerializer(serializers.Serializer):
    theme = serializers.CharField(required=False)
    lang = serializers.CharField(required=False)


class UserSerializer(serializers.ExcludeDeleteModelSerializer):
    avatar_url = serializers.SerializerMethodField()
    groups = serializers.BaseChoiceSerializer(many=True, read_only=True)
    preferences = UserPreferencesSerializer(required=False)

    class Meta:
        model = User
        exclude = ["password", "user_permissions", "avatar"]

    def get_avatar_url(self, obj: User) -> str | None:
        file_asset = obj.avatar
        if file_asset is None or file_asset.status != UploadStatus.READY:
            return None
        return get_asset_download_url(file_asset)


class UserUpdateSerializer(serializers.ExcludeAuditableModelSerializer):
    groups = serializers.PrimaryKeyRelatedField(many=True, queryset=Group.objects.all())
    preferences = UserPreferencesSerializer(required=False)

    class Meta:
        model = User
        exclude = ["username", "password", "last_login", "date_joined", "user_permissions", "avatar"]

    def validate_email(self, value: str) -> str:
        if not value:
            return value
        qs = User.objects.alive().filter(email__iexact=value)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError(_("A user with that email already exists."))
        return value

    def update(self, instance: User, validated_data: dict):
        # ``groups`` is a M2M, not a column, so it leaves the mapping before the
        # row update: ``None`` (omitted) keeps them, ``[]`` clears them.
        groups = validated_data.pop("groups", None)
        return services.update_user(instance, validated_data, groups=groups)


class UserCreateSerializer(UserUpdateSerializer):
    password = serializers.CharField(validators=[password_validation.validate_password])

    class Meta:
        model = User
        exclude = ["user_permissions", "last_login", "date_joined", "avatar"]

    def validate_username(self, value: str) -> str:
        if User.objects.alive().filter(username=value).exists():
            raise ValidationError(_("A user with that username already exists."))
        return value

    def create(self, validated_data: dict):
        groups = validated_data.pop("groups")
        return services.create_user(validated_data, groups=groups)


class UserAvatarFilePolicy(FilePolicyMixin):
    is_public = AVATAR_IS_PUBLIC
    allowed_file_types = AVATAR_FILE_TYPES


class UserSelfUpdateSerializer(UserAvatarFilePolicy, UserUpdateSerializer):
    # ``allow_null`` makes an explicit ``null`` mean "remove my avatar"; an
    # absent key still means "leave it alone".
    avatar = serializers.PrimaryKeyRelatedField(
        queryset=FileAsset.objects.filter(attachments__isnull=True),
        write_only=True,
        required=False,
        allow_null=True,
    )

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "preferences", "avatar"]

    def validate_avatar(self, value: FileAsset | None):
        if value is None:
            return None
        self.check_file(value.name)
        qs = User.all_objects.filter(avatar=value)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError(_("This file is already attached to another record."))
        return value

    def update(self, instance: User, validated_data: dict):
        return services.update_own_profile(instance, validated_data)


class UserSelfSerializer(serializers.Serializer):
    user = UserSerializer()
    permissions = PermissionSerializer(many=True)


class PasswordChangeSerializer(serializers.Serializer):
    new_password = serializers.CharField(validators=[password_validation.validate_password])

    def update(self, instance: User, validated_data: dict):
        return services.change_password(
            instance,
            new_password=validated_data["new_password"],
        )


class PasswordSelfChangeSerializer(PasswordChangeSerializer):
    old_password = serializers.CharField()

    def validate(self, attrs: dict):
        if attrs["new_password"] == attrs["old_password"]:
            raise ValidationError(_("The new password must be different from the current password."))
        return attrs

    def update(self, instance: User, validated_data: dict):
        return services.change_own_password(
            instance,
            old_password=validated_data["old_password"],
            new_password=validated_data["new_password"],
        )


class UserAvatarUploadUrlSerializer(UserAvatarFilePolicy, FileClientUploadSerializer):
    pass
