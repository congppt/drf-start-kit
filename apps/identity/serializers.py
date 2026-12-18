from djangorestframework_camel_case.settings import api_settings
from djangorestframework_camel_case.util import camelize
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from django.conf import settings
from django.contrib.auth import password_validation
from extensions import serializers, validators

from . import models, services


class PermissionSerializer(serializers.ModelSerializer):
    model = serializers.CharField(source="content_type.model", read_only=True)

    class Meta:
        model = models.Permission
        fields = ["id", "name", "model"]


class GroupSerializer(serializers.ModelSerializer):
    permissions = serializers.PrimaryKeyRelatedField(
        many=True, queryset=models.Permission.objects.all(), write_only=True
    )

    class Meta:
        model = models.Group
        fields = ["id", "name", "permissions"]


class TokenSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        # Add custom claims
        token.payload[settings.SIMPLE_JWT["USERNAME_CLAIM"]] = user.username
        # camelize token claims with similar rules as DRF JSON renderer
        token.payload = camelize(token.payload, **api_settings.JSON_UNDERSCOREIZE)

        return token


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(write_only=True, validators=[validators.EmailValidator()])

    def create(self, validated_data: dict):
        services.request_password_reset(validated_data["email"])
        return {}


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField(write_only=True)
    token = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True, validators=[password_validation.validate_password])

    def create(self, validated_data: dict):
        services.confirm_password_reset(
            uid=validated_data["uid"],
            token=validated_data["token"],
            new_password=validated_data["new_password"],
        )
        return {}
