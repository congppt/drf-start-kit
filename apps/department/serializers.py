from django.utils.translation import gettext_lazy as _
from extensions import serializers
from extensions.exceptions.presentation import ValidationError
from utils.sentinel import UNSET

from . import services
from .models import Department, DepartmentStatus


class DepartmentSerializer(serializers.HierarchySerializer):
    # ``status`` is derived: clients toggle ``is_active`` instead.
    is_active = serializers.BooleanField(required=False)

    class Meta:
        model = Department
        fields = ["code", "name", "status", "is_active", "parent", "path"]
        read_only_fields = ["path", "status"]

    def get_extra_kwargs(self) -> dict:
        # ``code`` is the primary key and the ``path`` prefix: immutable once stored.
        extra_kwargs = super().get_extra_kwargs()
        if self.instance is not None:
            extra_kwargs.setdefault("code", {})["read_only"] = True
        return extra_kwargs

    def validate(self, attrs: dict) -> dict:
        attrs = super().validate(attrs)
        # ``is_active`` is the API's on/off switch; translate it to the domain
        # value here, so the service only ever sees ``status``.
        if "is_active" in attrs:
            attrs["status"] = DepartmentStatus.ACTIVE if attrs.pop("is_active") else DepartmentStatus.INACTIVE
        parent = attrs["parent"] if "parent" in attrs else getattr(self.instance, "parent", None)
        status = attrs.get("status", getattr(self.instance, "status", DepartmentStatus.ACTIVE))
        if status == DepartmentStatus.ACTIVE and parent is not None and not parent.is_active:
            raise ValidationError({"parent": [_("A department cannot be active under an inactive parent.")]})
        return attrs

    def create(self, validated_data: dict) -> Department:
        return services.create_department(
            code=validated_data["code"],
            name=validated_data["name"],
            parent=validated_data.get("parent"),
            status=validated_data.get("status", DepartmentStatus.ACTIVE),
        )

    def update(self, instance: Department, validated_data: dict) -> Department:
        # ``parent`` needs the sentinel: an explicit ``null`` means "move to root",
        # while an omitted key means "keep the current parent".
        return services.update_department(
            instance,
            name=validated_data.get("name"),
            parent=validated_data["parent"] if "parent" in validated_data else UNSET,
            status=validated_data.get("status"),
        )
