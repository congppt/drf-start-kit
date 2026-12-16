from apps.user.models import User
from django.utils.translation import gettext_lazy as _
from extensions import models


class NotificationCategory(models.TextChoices):
    NORMAL = "normal", _("Thường")
    ALERT = "alert", _("Cảnh báo")
    REMINDER = "reminder", _("Nhắc nhở")

    @property
    def color(self) -> str:
        return {
            self.NORMAL: "#2563EB",
            self.ALERT: "#DC2626",
            self.REMINDER: "#D97706",
        }[self]


class Notification(models.Model):
    category = models.TextChoiceField(
        choices=NotificationCategory.choices, default=NotificationCategory.NORMAL
    )
    message = models.TextField()
    path = models.CharField(max_length=255, null=True)
    parameters = models.JSONField(default=dict)
    fragment = models.CharField(max_length=150, null=True)
    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    is_read = models.BooleanField(default=False, db_index=True)
    read_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "app_notification"
