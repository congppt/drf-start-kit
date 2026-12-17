from apps.attachment.models import FileAsset, UploadStatus
from apps.attachment.serializers import FileClientUploadSerializer, FilePolicyMixin
from apps.attachment.services import delete_assets, get_asset_download_url, save_assets
from apps.identity.models import Group
from apps.identity.serializers import PermissionSerializer
from apps.identity.services import blacklist_outstanding_refresh_tokens
from django.contrib.auth import password_validation
from django.db import transaction
from django.utils.translation import gettext_lazy as _
from extensions import serializers, validators
from extensions.audit.context import require_actor
from extensions.exceptions.application import Conflict
from extensions.exceptions.presentation import ValidationError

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


class UserUpdateSerializer(serializers.ModelSerializer):
    groups = serializers.PrimaryKeyRelatedField(many=True, queryset=Group.objects.all())
    preferences = UserPreferencesSerializer(required=False)

    class Meta:
        model = User
        exclude = ["username", "password", "last_login", "date_joined", "user_permissions", "avatar"]

    def validate_email(self, value: str):
        if not value:
            return value
        qs = User.objects.alive().filter(email__iexact=value)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError(_("A user with that email already exists."))
        return value

    def update(self, instance: User, validated_data: dict):
        performed_by = validated_data.pop("performed_by", None)
        groups = validated_data.pop("groups", None)
        for key, value in validated_data.items():
            setattr(instance, key, value)
        with transaction.atomic():
            instance.save(performed_by=performed_by)
            if groups is not None:
                instance.groups.set(groups)
        return instance


class UserCreateSerializer(UserUpdateSerializer):
    password = serializers.CharField(validators=[password_validation.validate_password])

    class Meta:
        model = User
        exclude = ["user_permissions", "last_login", "date_joined", "avatar"]

    def validate_username(self, value: str):
        if User.objects.alive().filter(username=value).exists():
            raise ValidationError(_("A user with that username already exists."))
        return value

    def create(self, validated_data: dict):
        groups = validated_data.pop("groups")
        with transaction.atomic():
            user = User.objects.create_user(**validated_data)
            user.groups.set(groups)
        return user


class UserAvatarFilePolicy(FilePolicyMixin):
    is_public = AVATAR_IS_PUBLIC
    allowed_file_types = AVATAR_FILE_TYPES


class UserSelfUpdateSerializer(UserAvatarFilePolicy, UserUpdateSerializer):
    avatar = serializers.PrimaryKeyRelatedField(
        queryset=FileAsset.objects.filter(attachments__isnull=True),
        write_only=True,
        required=False,
    )

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "preferences", "avatar"]

    def validate_avatar(self, value: FileAsset):
        if User.all_objects.filter(avatar=value).exclude(pk=self.instance.pk).exists():
            raise Conflict(_("This file is already attached to another record."))
        self.check_file(value.name)
        return value

    def update(self, instance: User, validated_data: dict):
        avatar = validated_data.get("avatar")
        previous = instance.avatar
        performed_by = validated_data.get("performed_by") or require_actor()
        with transaction.atomic():
            instance = super().update(instance, validated_data)
            if avatar is None:
                return instance
            save_assets(avatar, is_public=self.is_public, performed_by=performed_by)
            if previous is not None and previous.pk != avatar.pk:
                delete_assets(FileAsset.objects.filter(pk=previous.pk))
        return instance


class UserSelfSerializer(serializers.Serializer):
    user = UserSerializer()
    permissions = PermissionSerializer(many=True)


class PasswordChangeSerializer(serializers.Serializer):
    new_password = serializers.CharField(validators=[password_validation.validate_password])

    def update(self, instance: User, validated_data: dict):
        performed_by = validated_data.pop("performed_by", None)
        with transaction.atomic():
            instance.set_password(validated_data["new_password"])
            instance.save(performed_by=performed_by)
            blacklist_outstanding_refresh_tokens(instance)
        return instance


class PasswordSelfChangeSerializer(PasswordChangeSerializer):
    old_password = serializers.CharField()

    def validate_old_password(self, value: str):
        if not self.context["request"].user.check_password(value):
            raise ValidationError(_("The current password is incorrect."))
        return value

    def validate(self, attrs: dict):
        if attrs["new_password"] == attrs["old_password"]:
            raise ValidationError(_("The new password must be different from the current password."))
        return attrs


class UserAvatarUploadUrlSerializer(UserAvatarFilePolicy, FileClientUploadSerializer):
    pass
