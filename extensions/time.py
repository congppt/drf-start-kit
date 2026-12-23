"""Project clock helpers.

``TimeProvider`` is only the clock *source*: it holds the swappable ``now_fn``.
Everything else is a module-level function, so call sites stay simple and
``default=now`` keeps round-tripping through migrations.
"""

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


clock = TimeProvider()


def now() -> datetime:
    """Current instant from the swappable clock source.

    Module-level (not ``clock.now``) so ``default=now`` round-trips through
    migrations: a bound method deconstructs to the unbound ``TimeProvider.now``,
    which never compares equal to the model's default and makes
    ``makemigrations`` emit an ``AlterField`` on every run.
    """
    return clock.now()


def is_past(value: datetime) -> bool:
    return value <= now()


def is_future(value: datetime) -> bool:
    return value > now()


def ensure_aware(value: datetime) -> datetime:
    if timezone.is_naive(value):
        return timezone.make_aware(value)
    return value


def local_date(value: datetime | None = None) -> date:
    """Return the date of `value` (or of `now()`) in the current time zone."""
    return timezone.localdate(ensure_aware(value or now()))


def local_time(value: datetime | None = None) -> datetime:
    """Convert an aware `value` (or `now()`) to the current time zone."""
    return timezone.localtime(ensure_aware(value or now()))


def combine_local(date_: date, time_: time) -> datetime:
    return ensure_aware(datetime.combine(date_, time_))


def parse(value: str) -> datetime:
    """Parse an ISO 8601 string into an aware datetime (naive strings use the project time zone)."""
    parsed = dateparse.parse_datetime(value)
    if parsed is None:
        raise ValueError(f"Invalid datetime: {value!r}")
    return ensure_aware(parsed)
