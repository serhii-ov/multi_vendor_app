"""When a member works: the regular week and the exceptions to it."""

import uuid
from datetime import time

from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _

from .team import VendorMember

MIDNIGHT = time(0, 0)


def has_overlap(intervals) -> bool:
    """
    Whether any (weekday, start_time, end_time) intervals of one member overlap.
    Intervals that only touch (09:00-13:00, 13:00-18:00) do not.
    """
    intervals = sorted(intervals)
    return any(
        day == next_day and (end == MIDNIGHT or next_start < end)
        for (day, _start, end), (next_day, next_start, _end) in zip(intervals, intervals[1:])
    )


class WorkingHours(models.Model):
    """
    One interval of a member's regular week, in the vendor's time zone.

    A day may have several intervals (a lunch break) or none (a day off).
    An end_time of 00:00 means midnight at the end of that day.
    """

    class Weekday(models.IntegerChoices):  # same numbers as date.weekday()
        MONDAY = 0, _("Monday")
        TUESDAY = 1, _("Tuesday")
        WEDNESDAY = 2, _("Wednesday")
        THURSDAY = 3, _("Thursday")
        FRIDAY = 4, _("Friday")
        SATURDAY = 5, _("Saturday")
        SUNDAY = 6, _("Sunday")

    member = models.ForeignKey(VendorMember, on_delete=models.CASCADE, related_name="working_hours")
    weekday = models.PositiveSmallIntegerField(choices=Weekday.choices)
    start_time = models.TimeField()
    end_time = models.TimeField()

    class Meta:
        ordering = ["weekday", "start_time"]
        verbose_name_plural = _("working hours")
        constraints = [
            models.CheckConstraint(
                condition=Q(end_time__gt=F("start_time")) | Q(end_time=MIDNIGHT),
                name="vendors_hours_end_after_start",
            ),
            models.UniqueConstraint(
                fields=["member", "weekday", "start_time"], 
                name="vendors_hours_unique_start"
            ),
        ]

    def __str__(self):
        return f"{self.get_weekday_display()} {self.start_time:%H:%M}-{self.end_time:%H:%M}"


class TimeOff(models.Model):
    """A period when a member does not work, whatever their regular week says."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    member = models.ForeignKey(VendorMember, on_delete=models.CASCADE, related_name="time_off")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    reason = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["starts_at"]
        verbose_name_plural = _("time off")
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_at__gt=F("starts_at")), 
                name="vendors_time_off_end_after_start"
            ),
        ]

    def __str__(self):
        return f"{self.starts_at:%Y-%m-%d %H:%M} - {self.ends_at:%Y-%m-%d %H:%M}"
