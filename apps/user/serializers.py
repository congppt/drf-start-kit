from apps.attachment.models import FileAsset, UploadStatus
from apps.attachment.serializers import FileClientUploadSerializer, FilePolicyMixin
from apps.attachment.services import get_asset_download_url
from apps.department.models import Department, DepartmentStatus
from apps.identity.models import Group
from apps.identity.serializers import PermissionSerializer
from django.contrib.auth import password_validation
from django.utils.translation import gettext_lazy as _
from extensions import serializers, validators
from extensions.exceptions.presentation import ValidationError
from utils.sentinel import UNSET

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


class UserUpdateSerializer(serializers.ModelSerializer):
    groups = serializers.PrimaryKeyRelatedField(many=True, queryset=Group.objects.all())
    # Only an active department may receive members.
    department = serializers.PrimaryKeyRelatedField(
        queryset=Department.objects.filter(status=DepartmentStatus.ACTIVE),
        required=False,
    )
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
        # Explicit per field: the writable set is pinned here, so a new model
        # field never reaches the service without a deliberate mapping.
        command = services.UpdateUserCommand(
            groups=validated_data.get("groups", UNSET),
            email=validated_data.get("email", UNSET),
            first_name=validated_data.get("first_name", UNSET),
            last_name=validated_data.get("last_name", UNSET),
            department=validated_data.get("department", UNSET),
            preferences=validated_data.get("preferences", UNSET),
            is_active=validated_data.get("is_active", UNSET),
            is_staff=validated_data.get("is_staff", UNSET),
            is_superuser=validated_data.get("is_superuser", UNSET),
        )
        return services.update_user(instance, command)


class UserCreateSerializer(UserUpdateSerializer):
    password = serializers.CharField(validators=[password_validation.validate_password])
    # ``department`` is NOT NULL on the model: required here, still active-only.
    department = serializers.PrimaryKeyRelatedField(
        queryset=Department.objects.filter(status=DepartmentStatus.ACTIVE),
        required=True,
    )

    class Meta:
        model = User
        exclude = ["user_permissions", "last_login", "date_joined", "avatar"]

    def validate_username(self, value: str) -> str:
        if User.objects.alive().filter(username=value).exists():
            raise ValidationError(_("A user with that username already exists."))
        return value

    def create(self, validated_data: dict):
        return services.create_user(
            services.CreateUserCommand(
                username=validated_data["username"],
                password=validated_data["password"],
                groups=validated_data["groups"],
                department=validated_data["department"],
                email=validated_data.get("email", ""),
                first_name=validated_data.get("first_name", ""),
                last_name=validated_data.get("last_name", ""),
                preferences=validated_data.get("preferences") or {},
                is_active=validated_data.get("is_active", True),
                is_staff=validated_data.get("is_staff", False),
                is_superuser=validated_data.get("is_superuser", False),
            )
        )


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
        self.check_file(value.name)
        qs = User.all_objects.filter(avatar=value)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError(_("This file is already attached to another record."))
        return value

    def update(self, instance: User, validated_data: dict):
        command = services.UpdateOwnProfileCommand(
            email=validated_data.get("email", UNSET),
            first_name=validated_data.get("first_name", UNSET),
            last_name=validated_data.get("last_name", UNSET),
            preferences=validated_data.get("preferences", UNSET),
        )
        return services.update_own_profile(
            instance,
            command,
            avatar=validated_data.get("avatar"),
            is_public=self.is_public,
        )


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
