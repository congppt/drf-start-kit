from extensions.models.expressions import QuerySet
from extensions.time import clock

from .models import Notification


def mark_as_read(queryset: QuerySet[Notification]) -> int:
    return queryset.filter(is_read=False).update(is_read=True, read_at=clock.now())