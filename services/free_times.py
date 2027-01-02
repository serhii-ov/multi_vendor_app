"""
When a service can be booked: working hours minus time off minus times that have passed.

Everything is calculated in UTC and only the week is read on the clocks of the business,
so days when the clocks change work too.
"""

from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.db.models import Prefetch
from django.utils import timezone

from vendors.models import MIDNIGHT, TimeOff, VendorMember, WorkingHours

from .models import Service

STEP = timedelta(minutes=15)  # a service can start at every quarter of an hour
MAX_DAYS_AHEAD = 90  # also in frontend/src/pages/FreeTimes.tsx
DAY = timedelta(days=1)

Span = tuple[datetime, datetime]


def bookable_members():
    """Suspended people and blocked accounts cannot be booked."""
    return VendorMember.objects.filter(suspended_at=None, user__is_active=True)


def today_in(zone: str) -> date:
    return timezone.now().astimezone(ZoneInfo(zone)).date()


def free_times(service: Service, day: date) -> list[dict]:
    """
    Start times on `day` in the time zone of the business, when the whole service fits:
    [{"starts_at": datetime, "provider_ids": [who is free then]}]. The service may end on
    the next day, if the person works past midnight.
    """
    zone = service.vendor.timezone
    if day < today_in(zone):
        return []
    now = timezone.now()
    day_start, day_end = _moment(day, MIDNIGHT, zone), _moment(day + DAY, MIDNIGHT, zone)
    length = timedelta(minutes=service.duration_minutes)

    found: dict[datetime, list] = {}
    for member in _providers(service, day, day_start, day_end + length):
        free = _subtract(_working_spans(member, day, zone), _busy_spans(member))
        for start in _starts(free, length):
            if start > now and day_start <= start < day_end:
                found.setdefault(start, []).append(member.pk)
    return [{"starts_at": start, "provider_ids": found[start]} for start in sorted(found)]


def _providers(service: Service, day: date, start: datetime, end: datetime):
    """With only the hours and time off that matter between `start` and `end`."""
    weekdays = [day.weekday(), (day + DAY).weekday()]
    return bookable_members().filter(services=service).prefetch_related(
        Prefetch("working_hours", queryset=WorkingHours.objects.filter(weekday__in=weekdays)),
        Prefetch("time_off", queryset=TimeOff.objects.filter(starts_at__lt=end, ends_at__gt=start)),
    )


def _busy_spans(member: VendorMember) -> list[Span]:
    """When the member cannot work, sorted. Bookings belong here too, once they exist."""
    return sorted((off.starts_at, off.ends_at) for off in member.time_off.all())


def _working_spans(member: VendorMember, day: date, zone: str) -> list[Span]:
    """Hours on `day` and the next one. Those that touch are joined, also at midnight."""
    spans = []
    for current in (day, day + DAY):
        for hours in member.working_hours.all():
            if hours.weekday == current.weekday():
                last_day = current + DAY if hours.end_time == MIDNIGHT else current
                spans.append((
                    _moment(current, hours.start_time, zone), _moment(last_day, hours.end_time, zone),
                ))
    joined: list[Span] = []
    for start, end in sorted(spans):
        if end <= start:
            continue  # the clocks skipped it
        if joined and start <= joined[-1][1]:
            joined[-1] = (joined[-1][0], max(end, joined[-1][1]))
        else:
            joined.append((start, end))
    return joined


def _subtract(spans: list[Span], busy: list[Span]) -> list[Span]:
    """What is left of `spans`. `busy` must be sorted; its spans may overlap."""
    left = []
    for start, end in spans:
        for busy_start, busy_end in busy:
            if busy_end <= start or busy_start >= end:
                continue
            if busy_start > start:
                left.append((start, busy_start))
            start = busy_end
        if start < end:
            left.append((start, end))
    return left


def _starts(spans: list[Span], length: timedelta):
    """
    The beginning of each span and every quarter of an hour in it, if `length` fits. The
    beginning counts, so that someone who works 09:10-10:10 can be booked for an hour.
    """
    for span_start, end in spans:
        start = _round_up(span_start, timedelta(minutes=1))
        while start + length <= end:
            yield start
            start = _round_up(start + timedelta(minutes=1), STEP)


def _round_up(moment: datetime, step: timedelta) -> datetime:
    """All time zones are whole quarters away from UTC, so this fits their clocks as well."""
    over = (moment - datetime(1970, 1, 1, tzinfo=dt_timezone.utc)) % step
    return moment + (step - over) if over else moment


def _moment(day: date, clock: time, zone: str) -> datetime:
    return datetime.combine(day, clock, ZoneInfo(zone)).astimezone(dt_timezone.utc)
