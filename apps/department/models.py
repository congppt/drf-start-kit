from django.conf import settings
from django.utils.translation import gettext_lazy as _

from extensions import models, time
from extensions.models.expressions import F, Q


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


class Membership(models.Model):
    """A user's membership in a department, with its own validity window.

    ``started_at`` is set on insert; ``ended_at`` closes the membership. Only one
    open row (``ended_at`` NULL) may exist per user and department, so history is
    kept as closed rows.

    ``is_active`` is ``ended_at IS NULL`` materialized as a stored generated
    column: it is never written by hand, cannot drift, and is indexable so the
    API can filter memberships without a ``NULL`` predicate.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    department = models.ForeignKey(
        Department,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    started_at = models.DateTimeField(default=time.now)
    ended_at = models.DateTimeField(null=True)
    is_active = models.GeneratedField(
        expression=Q(ended_at__isnull=True),
        output_field=models.BooleanField(),
        db_persist=True,
        db_index=True,
    )

    class Meta:
        db_table = "app_department_membership"
        ordering = ["department_id", "user_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "department"],
                condition=Q(is_active=True),
                name="uq_membership_open_user_department",
                violation_error_message=_("The user already has an open membership in this department."),
            ),
            models.CheckConstraint(
                condition=Q(ended_at__isnull=True) | Q(ended_at__gte=F("started_at")),
                name="ck_membership_ended_after_started",
                violation_error_message=_("A membership cannot end before it starts."),
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user_id}@{self.department_id}"
