"""
When a service can be booked: working hours minus time off, bookings and times that have passed.

Everything is calculated in UTC and only the week is read on the clocks of the business,
so days when the clocks change work too.
"""

from copy import copy
from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.db.models import Prefetch
from django.utils import timezone

from services.models import Service
from services.public import bookable_members
from vendors.models import MIDNIGHT, TimeOff, VendorMember

from .models import Booking

STEP = timedelta(minutes=15)  # a service can start at every quarter of an hour
MAX_DAYS_AHEAD = 90  # also in frontend/src/pages/TimePicker.tsx
# For customers, so that nobody is surprised. The business itself can book at once, for example
# someone who walks in. Also in frontend/src/pages/FreeTimes.tsx
CUSTOMER_NOTICE = timedelta(hours=2)
NO_NOTICE = timedelta(0)
DAY = timedelta(days=1)

Span = tuple[datetime, datetime]


def today_in(zone: str) -> date:
    return timezone.now().astimezone(ZoneInfo(zone)).date()


def day_span(day: date, zone: str) -> Span:
    """From midnight to midnight, which is not always 24 hours."""
    return _moment(day, MIDNIGHT, zone), _moment(day + DAY, MIDNIGHT, zone)


def free_times(
    service: Service, day: date, moving: Booking | None = None, notice: timedelta = NO_NOTICE,
) -> list[dict]:
    """
    Start times on `day` in the time zone of the business, when the whole service fits:
    [{"starts_at": datetime, "provider_ids": [who is free then]}]. The service may end on
    the next day, if the person works past midnight.

    `moving` is a booking that gets another time: its present one counts as free for others,
    but is not offered again. `service` is then what as_booked() returns.
    `notice`: how long from now the first time may be.
    """
    if day < today_in(service.vendor.timezone):
        return []
    return _times_on(day, service, _providers(service, day, day, moving), moving, notice)


def as_booked(booking: Booking, service: Service) -> Service:
    """A copy of `service`, not to be saved, with the duration and break it had when it was booked."""
    service = copy(service)
    service.duration_minutes = (booking.ends_at - booking.starts_at) // timedelta(minutes=1)
    service.break_minutes = (booking.blocked_until - booking.ends_at) // timedelta(minutes=1)
    return service


def next_free_day(
    service: Service, after: date, member_id=None, moving: Booking | None = None,
    notice: timedelta = NO_NOTICE,
) -> date | None:
    """
    The first day later than `after` with a free time, of anyone if `member_id` is None.
    `moving` and `notice`: see free_times().
    """
    today = today_in(service.vendor.timezone)
    last = today + timedelta(days=MAX_DAYS_AHEAD)
    if after >= last:
        return None
    day = max(after + DAY, today)
    members = [
        m for m in _providers(service, day, last, moving) if member_id is None or m.pk == member_id
    ]
    while day <= last:
        if _times_on(day, service, members, moving, notice):
            return day
        day += DAY
    return None


def _times_on(
    day: date, service: Service, members, moving: Booking | None, notice: timedelta,
) -> list[dict]:
    """See free_times(). `members` come from _providers()."""
    zone = service.vendor.timezone
    now = timezone.now()
    day_start, day_end = day_span(day, zone)
    length = timedelta(minutes=service.duration_minutes)
    pause = timedelta(minutes=service.break_minutes)

    found: dict[datetime, list] = {}
    for member in members:
        free = _subtract(_working_spans(member, day, zone), _busy_spans(member, pause))
        for start in _starts(free, length):
            if moving and (member.user_id, start) == (moving.provider_id, moving.starts_at):
                continue
            if start > now and start >= now + notice and day_start <= start < day_end:
                found.setdefault(start, []).append(member.pk)
    return [{"starts_at": start, "provider_ids": found[start]} for start in sorted(found)]


def works_at(member: VendorMember, start: datetime, end: datetime, zone: str) -> bool:
    """Whether the hours and time off of `member` allow work from `start` to `end`."""
    day = start.astimezone(ZoneInfo(zone)).date()
    free = _subtract(_working_spans(member, day, zone), _time_off_spans(member))
    return any(free_start <= start and end <= free_end for free_start, free_end in free)


def _providers(service: Service, first_day: date, last_day: date, moving: Booking | None):
    """With the hours, time off and bookings that matter on these days."""
    zone = service.vendor.timezone
    start = _moment(first_day, MIDNIGHT, zone)
    # What begins on the last day may end on the next one.
    end = _moment(last_day + DAY, MIDNIGHT, zone) + timedelta(
        minutes=service.duration_minutes + service.break_minutes)
    return bookable_members().filter(services=service).select_related("user").prefetch_related(
        "working_hours",
        Prefetch("time_off", queryset=TimeOff.objects.filter(starts_at__lt=end, ends_at__gt=start)),
        # Of the person, so those in other businesses count too
        Prefetch("user__provided_bookings", queryset=Booking.objects.filter(
            starts_at__lt=end, blocked_until__gt=start).exclude(status=Booking.Status.CANCELLED).exclude(
                pk=moving and moving.pk)),
    )


def _time_off_spans(member: VendorMember) -> list[Span]:
    return sorted((off.starts_at, off.ends_at) for off in member.time_off.all())


def _busy_spans(member: VendorMember, pause: timedelta) -> list[Span]:
    """
    When the member cannot be booked, sorted. A service with a break of `pause` must also end
    that long before the next booking. Breaks only separate bookings: they may lie outside
    the working hours.
    """
    booked = ((b.starts_at - pause, b.blocked_until) for b in member.user.provided_bookings.all())
    return sorted([*_time_off_spans(member), *booked])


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
