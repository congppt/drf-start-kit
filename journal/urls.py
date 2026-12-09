from extensions import routers

from .viewsets import LogViewSet

router = routers.ExtendedDefaultRouter()
router.register(r"logs", LogViewSet, basename="journal")

urlpatterns = router.urls
