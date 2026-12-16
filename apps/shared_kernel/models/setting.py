from extensions import models


class SystemSetting(models.Model):
    """Key-value system configuration (dbml: config)."""

    key = models.CharField(max_length=50, primary_key=True)
    value = models.CharField(max_length=150)

    class Meta:
        db_table = "app_system_setting"
