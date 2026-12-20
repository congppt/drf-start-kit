from extensions import filters, permissions, viewsets

from . import models, serializers


class DepartmentFilter(filters.FilterSet):
    class Meta:
        model = models.Department
        fields = ["status", "parent"]


class DepartmentViewSet(viewsets.ModelViewSet):
    queryset = models.Department.objects.select_related("parent").all()
    serializer_class = serializers.DepartmentSerializer
    permission_classes = [permissions.DjangoModelPermissions]
    filterset_class = DepartmentFilter
    search_fields = ["code", "name"]
    ordering_fields = ["code", "name"]
    ordering = ["code"]
