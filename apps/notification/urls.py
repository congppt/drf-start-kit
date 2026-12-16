from extensions import routers

from .viewsets import NotificationViewSet

router = routers.DefaultRouter()
router.register(r'notifications', NotificationViewSet, basename='notification')

urlpatterns = router.urls