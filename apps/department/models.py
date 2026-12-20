from django.utils.translation import gettext_lazy as _
from extensions import models


class DepartmentStatus(models.TextChoices):
    ACTIVE = "active", _("Active")
    INACTIVE = "inactive", _("Inactive")
    CASCADED_INACTIVE = "cascaded_inactive", _("Cascaded inactive")


class Department(models.HierarchyMixin):
    """Organization unit; the user-facing ``code`` is the primary key."""

    code = models.CharField(primary_key=True, max_length=10)
    name = models.CharField(max_length=150)
    status = models.TextChoiceField(
        max_length=20,
        choices=DepartmentStatus,
        default=DepartmentStatus.ACTIVE,
    )

    class Meta:
        db_table = "app_department"
        ordering = ["code"]

    @property
    def is_active(self) -> bool:
        """Derived from ``status``; a cascaded unit counts as inactive too."""
        return self.status == DepartmentStatus.ACTIVE

    def __str__(self) -> str:
        return self.name
