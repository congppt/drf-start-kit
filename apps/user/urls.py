from extensions import routers

from .viewsets import UserViewSet

router = routers.ExtendedDefaultRouter()
router.register(r"users", UserViewSet, basename="user")
urlpatterns = router.urls
