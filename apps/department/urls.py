from extensions import routers

from .viewsets import DepartmentViewSet

router = routers.ExtendedDefaultRouter()
router.register(r"departments", DepartmentViewSet, basename="department")

urlpatterns = router.urls
