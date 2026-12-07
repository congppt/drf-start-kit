from collections.abc import Callable
from datetime import date, datetime, tzinfo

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

    def local_date(self, value: datetime | None = None) -> date:
        """Return the date of `value` (or of `now()`) in the current time zone."""
        return timezone.localdate(value or self.now())

    def local_time(self, value: datetime | None = None, tz: tzinfo | None = None) -> datetime:
        """Convert an aware `value` (or `now()`) to `tz`, defaulting to the current time zone."""
        return timezone.localtime(value or self.now(), tz)

    def parse(self, value: str, tz: tzinfo | None = None) -> datetime:
        """Parse an ISO 8601 string into an aware datetime; naive input is read in `tz`."""
        parsed = dateparse.parse_datetime(value)
        if parsed is None:
            raise ValueError(f"Invalid datetime: {value!r}")
        return parsed if timezone.is_aware(parsed) else timezone.make_aware(parsed, tz)

    def current_timezone(self) -> tzinfo:
        return timezone.get_current_timezone()


clock = TimeProvider()
