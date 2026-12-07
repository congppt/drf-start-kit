from rest_framework_extensions import routers

from .viewsets import FileViewSet

router = routers.ExtendedDefaultRouter()
router.register(r"files", FileViewSet, basename="file")
urlpatterns = router.urls
