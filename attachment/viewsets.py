from djangorestframework_camel_case.parser import CamelCaseMultiPartParser
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from extensions import permissions, throttling

from . import serializers


class FileViewSet(viewsets.GenericViewSet):
    """Temporary document uploads, linked to a record later by ``fileId``."""

    permission_classes = [permissions.IsAuthenticated]

    def _create(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(performed_by=request.user)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(
        detail=False,
        methods=["post"],
        url_path="temporary",
        serializer_class=serializers.DocumentServerUploadSerializer,
        parser_classes=[CamelCaseMultiPartParser],
        throttle_classes=[throttling.scoped_rate_throttle("30/minute", "file_temporary_upload")],
    )
    def upload_temporary(self, request):
        return self._create(request)

    @action(
        detail=False,
        methods=["post"],
        url_path="presigned-upload-url",
        serializer_class=serializers.DocumentPresignedUploadSerializer,
        throttle_classes=[throttling.scoped_rate_throttle("30/minute", "file_presigned_upload")],
    )
    def generate_upload_url(self, request):
        return self._create(request)
