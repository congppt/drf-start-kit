from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response

from extensions import filters, mixins, permissions, viewsets

from . import services, models, serializers


class NotificationFilter(filters.FilterSet):
    class Meta:
        model = models.Notification
        fields = ["category", "is_read"]


class NotificationViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = models.Notification.objects.all()
    serializer_class = serializers.NotificationSerializer
    ordering = ["-id"]
    search_fields = ["message"]
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = super().get_queryset()
        queryset = queryset.filter(recipient=self.request.user)
        return queryset

    @action(detail=True, methods=["post"], url_path="mark-as-read")
    def mark_as_read(self, request, pk=None):
        notification = self.get_object()
        services.mark_as_read(models.Notification.objects.filter(pk=notification.pk))
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["post"], url_path="mark-all-as-read")
    def mark_all_as_read(self, request):
        queryset = self.filter_queryset(self.get_queryset())
        services.mark_as_read(queryset)
        return Response(status=status.HTTP_204_NO_CONTENT)