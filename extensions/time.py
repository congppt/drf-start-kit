from collections.abc import Callable
from datetime import date, datetime, time

from django.utils import dateparse, timezone


class TimeProvider:
    def __init__(self, now_fn: Callable[[], datetime] = timezone.now):
        self._now_fn = now_fn

    def _set_now_fn(self, now_fn: Callable[[], datetime] = timezone.now) -> None:
        """Test hook: swap the clock source; call with no argument to restore `timezone.now`."""
        self._now_fn = now_fn

    def now(self) -> datetime:
        return self._now_fn()

    def is_past(self, value: datetime) -> bool:
        return value <= self.now()

    def is_future(self, value: datetime) -> bool:
        return value > self.now()

    def ensure_aware(self, value: datetime) -> datetime:
        if timezone.is_naive(value):
            return timezone.make_aware(value)
        return value

    def local_date(self, value: datetime | None = None) -> date:
        """Return the date of `value` (or of `now()`) in the current time zone."""
        return timezone.localdate(self.ensure_aware(value or self.now()))

    def local_time(self, value: datetime | None = None) -> datetime:
        """Convert an aware `value` (or `now()`) to the current time zone."""
        return timezone.localtime(self.ensure_aware(value or self.now()))

    def combine_local(self, date_: date, time_: time) -> datetime:
        return self.ensure_aware(datetime.combine(date_, time_))

    def parse(self, value: str) -> datetime:
        """Parse an ISO 8601 string into an aware datetime (naive strings use the project time zone)."""
        parsed = dateparse.parse_datetime(value)
        if parsed is None:
            raise ValueError(f"Invalid datetime: {value!r}")
        return self.ensure_aware(parsed)


clock = TimeProvider()