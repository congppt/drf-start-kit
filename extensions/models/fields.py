"""Model fields that route through project helpers (e.g. ``extensions.time.now``)."""

from django.db.models import DateTimeField as DjangoDateTimeField
from extensions import time


class DateTimeField(DjangoDateTimeField):
    """
    Drop-in ``DateTimeField`` whose ``auto_now`` / ``auto_now_add`` use ``extensions.time.now()``.

    Exported as ``extensions.models.DateTimeField`` in place of Django's class so
    app models that import from ``extensions.models`` get a swappable clock.
    """

    def pre_save(self, model_instance, add):
        if self.auto_now or (self.auto_now_add and add):
            value = time.now()
            setattr(model_instance, self.attname, value)
            return value
        return super().pre_save(model_instance, add)
