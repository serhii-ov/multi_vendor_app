"""Members setting their own work time."""

from datetime import datetime, time, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import status

from common.links import page_link
from outbox.services import queue_email
from vendors.models import (
    MIDNIGHT, TimeOff, Vendor, VendorMember, WorkingHours, has_overlap,
    )
from vendors.signals import work_time_changed
from .exceptions import VendorError


DAY = timedelta(days=1)
WEEK = timedelta(days=7)


def set_working_hours(member: VendorMember, intervals: list[dict]) -> int:
    """
    Replace the member's whole week. Returns how many bookings do not fit the work time any more.

    `intervals` are dicts with weekday, start_time and end_time. Overlaps are checked here
    too, so callers other than the API cannot save them.
    """
    week = [(i["weekday"], i["start_time"], i["end_time"]) for i in intervals]
    if has_overlap(week):
        raise VendorError(
            _("Intervals on the same day must not overlap."), "working_hours_overlap"
        )
    with transaction.atomic():
        # One change at a time per person, not per member: their other businesses count too.
        get_user_model().objects.select_for_update().get(pk=member.user_id)
        vendor = find_conflicting_vendor(member, week)
        if vendor:
            raise VendorError(
                conflict_message(vendor), "working_hours_conflict", status.HTTP_409_CONFLICT
            )
        before = work_time_of(member)
        member.working_hours.all().delete()
        WorkingHours.objects.bulk_create(WorkingHours(member=member, **i) for i in intervals)
        return report_work_time(before)


def add_time_off(member: VendorMember, **fields) -> tuple[TimeOff, int]:
    """Returns it and how many bookings do not fit the work time any more."""
    with transaction.atomic():
        # Nobody can book the person meanwhile, or that booking would not be counted.
        get_user_model().objects.select_for_update().get(pk=member.user_id)
        before = work_time_of(member)
        time_off = TimeOff.objects.create(member=member, **fields)
        return time_off, report_work_time(before)


def work_time_of(member: VendorMember) -> VendorMember:
    """A copy of `member` that keeps the present hours and time off."""
    return VendorMember.objects.select_related("user", "vendor").prefetch_related(
        "working_hours", "time_off").get(pk=member.pk)


def report_work_time(before: VendorMember, by_platform: bool = False) -> int:
    """Call after a change, with the copy made before it. Returns how many bookings do not fit."""
    answers = work_time_changed.send(
        sender=VendorMember, member=work_time_of(before), before=before, by_platform=by_platform)
    return sum(count for _receiver, count in answers)


def conflict_message(vendor: Vendor) -> str:
    return _("These hours overlap with working hours at %(name)s.") % {"name": vendor.name}


def find_conflicting_vendor(member: VendorMember, intervals) -> Vendor | None:
    """
    Another active business where the same person already works during `intervals`:
    (weekday, start_time, end_time) tuples in the time zone of member.vendor.
    """
    spans = [_span(*i) for i in intervals]
    if not spans:
        return None
    others = (
        VendorMember.objects.filter(
            user_id=member.user_id, vendor__is_active=True, suspended_at=None
        )
        .exclude(pk=member.pk)
        .select_related("vendor")
        .prefetch_related("working_hours")
    )
    for other in others:
        other_spans = [
            _span(h.weekday, h.start_time, h.end_time) for h in other.working_hours.all()
        ]
        if not other_spans:
            continue
        for shift in _clock_differences(member.vendor.timezone, other.vendor.timezone):
            if any(
                _spans_overlap(start - shift, length, other_start, other_length)
                for start, length in spans
                for other_start, other_length in other_spans
            ):
                return other.vendor
    return None


def notify_members_with_conflicts(vendor: Vendor, reason: str) -> None:
    """`vendor` has a new time zone ("timezone") or was reopened ("reopened")."""
    if not vendor.is_active:
        return
    members = vendor.memberships.filter(suspended_at=None)
    for member in members.select_related("user", "vendor").prefetch_related("working_hours"):
        notify_member_with_conflict(member, reason)


def notify_member_with_conflict(member: VendorMember, reason: str) -> None:
    """
    Email the member if their hours now overlap with their hours elsewhere. Only they are
    told: the other job is private. `reason` is timezone, reopened or restored.
    """
    other = find_conflicting_vendor(
        member, [(h.weekday, h.start_time, h.end_time) for h in member.working_hours.all()]
    )
    if other is None:
        return
    queue_email(
        member.user.email,
        _("Check your working hours at %(name)s") % {"name": member.vendor.name},
        render_to_string("vendors/emails/working_hours_conflict.txt", {
            "vendor": member.vendor, "other": other, "reason": reason,
            "businesses_url": page_link("businesses"),
        }),
    )


def _span(weekday: int, start: time, end: time) -> tuple[timedelta, timedelta]:
    """(time since Monday 00:00, length)"""
    start_at = datetime.combine(datetime.min, start) - datetime.min
    end_at = DAY if end == MIDNIGHT else datetime.combine(datetime.min, end) - datetime.min
    return weekday * DAY + start_at, end_at - start_at


def _spans_overlap(start_a, length_a, start_b, length_b) -> bool:
    """The week is a circle: Sunday night in one zone may be Monday in another."""
    return (start_b - start_a) % WEEK < length_a or (start_a - start_b) % WEEK < length_b


def _clock_differences(zone_a: str, zone_b: str) -> set[timedelta]:
    """
    How far zone_a's clocks are ahead of zone_b's during the coming year. There can be
    several values, because zones change to summer time on different dates or not at all.
    """
    if zone_a == zone_b:
        return {timedelta(0)}
    a, b = ZoneInfo(zone_a), ZoneInfo(zone_b)
    now = timezone.now().astimezone(dt_timezone.utc)
    days = (now + n * DAY for n in range(367))
    return {day.astimezone(a).utcoffset() - day.astimezone(b).utcoffset() for day in days}
