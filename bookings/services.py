"""Making, moving, cancelling and finishing bookings. Access is checked in the views."""

from contextlib import contextmanager
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import status

from audit.services import Action, record
from services.models import Service
from services.public import bookable_members
from vendors.models import Vendor, VendorMember
from vendors.services import VendorError

from .emails import send_affected, send_cancelled, send_created, send_moved, send_reminder
from .free_times import (
    CUSTOMER_NOTICE, MAX_DAYS_AHEAD, NO_NOTICE, as_booked, day_span, free_times, works_at,
)
from .models import Booking

Status = Booking.Status
Side = Booking.Side

REMIND_BEFORE = timedelta(days=1)
REMINDER_GAP = timedelta(hours=2)


def create_booking(customer, service: Service, starts_at: datetime, member_id=None, seen_price=None) -> Booking:
    """
    Book `service`, with any free person if `member_id` is None. `seen_price` is the (price,
    currency) the customer saw: if it has changed since, nothing is booked.
    """
    return _create(service, starts_at, member_id, seen_price, CUSTOMER_NOTICE, customer=customer)


def enter_booking(
    service: Service, starts_at: datetime, name: str, phone: str = "", member_id=None, actor=None,
    seen_price=None,
) -> Booking:
    """The business books a free time for someone without an account, who called or came by."""
    return _create(
        service, starts_at, member_id, seen_price, NO_NOTICE, actor=actor, guest_name=name, guest_phone=phone)


def _create(service, starts_at, member_id, seen_price, notice, actor=None, **customer) -> Booking:
    """`customer` are the fields that say who comes: `customer`, or `guest_name` and `guest_phone`."""
    with _saving():
        service = _lock_calendar(customer.get("customer"), service)
        if seen_price and seen_price != (service.price, service.vendor.currency):
            raise VendorError(
                _("The price has changed. Reload the page to see the new one."),
                "price_changed", status.HTTP_409_CONFLICT,
            )
        provider = _choose_provider(service, starts_at, member_id, notice)
        ends_at = starts_at + timedelta(minutes=service.duration_minutes)
        booking = Booking.objects.create(
            vendor=service.vendor, service=service, provider=provider,
            starts_at=starts_at, ends_at=ends_at,
            blocked_until=ends_at + timedelta(minutes=service.break_minutes),
            service_name=service.name, price=service.price, currency=service.vendor.currency,
            remind_at=_remind_at(starts_at) if customer.get("customer") else None,
            **customer,
        )
        send_created(booking, actor)
        return booking


def service_to_move(booking: Booking) -> Service:
    """As it was booked, for the free times. Raises if the booking cannot be moved."""
    _refuse_unless_confirmed(booking)
    _refuse_if_begun(booking)
    service = booking.service
    if not service or service.is_hidden or not booking.vendor.is_active:
        raise _not_bookable()
    return as_booked(booking, service)


def move_booking(booking: Booking, starts_at: datetime, side: str, member_id=None, actor=None) -> Booking:
    """
    To another free time, person or both. Keeps the price and the duration. If `member_id` is
    None, the same person if they are free then, or else anyone.
    """
    with _saving():
        if not booking.service:
            raise _not_bookable()
        service = _lock_calendar(booking.customer, booking.service)
        booking = _lock_confirmed(booking)
        _refuse_if_begun(booking)
        provider = _choose_provider(
            as_booked(booking, service), starts_at, member_id,
            CUSTOMER_NOTICE if side == Side.CUSTOMER else NO_NOTICE, moving=booking)
        old_start, old_provider = booking.starts_at, booking.provider
        shift = starts_at - old_start
        booking.provider = provider
        booking.starts_at = starts_at
        booking.ends_at += shift
        booking.blocked_until += shift
        booking.remind_at = _remind_at(starts_at) if booking.customer else None
        booking.save(update_fields=["provider", "starts_at", "ends_at", "blocked_until", "remind_at"])
        if side == Side.BUSINESS:
            _record(Action.BOOKING_MOVED, booking, actor, old_starts_at=old_start.isoformat())
        send_moved(booking, old_start, old_provider, side, actor)
        return booking


@contextmanager
def _saving():
    try:
        with transaction.atomic():
            yield
    except IntegrityError as exc:
        # The database has the last word, should the locks ever miss something.
        if "bookings_no_double_booking" in str(exc):
            raise _not_free() from exc
        raise


def _remind_at(starts_at: datetime) -> datetime | None:
    """Nobody needs a reminder soon after the email about the booking itself."""
    remind_at = starts_at - REMIND_BEFORE
    return remind_at if remind_at > timezone.now() + REMINDER_GAP else None


def queue_reminders() -> int:
    """Of bookings that begin within a day. Returns how many. May run several times at once."""
    now = timezone.now()
    count = 0
    while True:
        with transaction.atomic():
            booking = Booking.objects.select_for_update(
                of=("self",), no_key=True, skip_locked=True,
            ).select_related("vendor", "customer", "provider").filter(
                remind_at__lte=now, starts_at__gt=now, status=Status.CONFIRMED,
            ).order_by("remind_at").first()
            if booking is None:
                return count
            booking.remind_at = None
            booking.save(update_fields=["remind_at"])
            send_reminder(booking)
            count += 1


def _not_free() -> VendorError:
    return VendorError(
        _("This time is no longer free. Please choose another one."), "not_free",
        status.HTTP_409_CONFLICT,
    )


def _not_bookable() -> VendorError:
    return VendorError(
        _("This service can no longer be booked."), "not_bookable", status.HTTP_409_CONFLICT
    )


def _lock_calendar(customer, service: Service) -> Service:
    """
    Nobody can book the same people, suspend or remove them, edit the service or close the
    business until this booking is saved. Returns the current service.

    Always in this order, which the other functions follow too, so that two requests never
    wait for each other. `no_key` still lets others add rows that point to these.
    """
    people = Q(vendor_memberships__services=service)
    if customer:
        people |= Q(pk=customer.pk)
    ids = set(get_user_model().objects.filter(people).values_list("pk", flat=True))
    locked_users = list(
        get_user_model().objects.select_for_update(no_key=True).filter(pk__in=ids).order_by("pk")
    )
    if customer and not any(user.pk == customer.pk and user.is_active for user in locked_users):
        # Deleted while this request was waiting: nobody would cancel the booking any more.
        raise VendorError(
            _("This account has been deleted."), "account_deleted", status.HTTP_409_CONFLICT
        )
    vendor = Vendor.objects.select_for_update(no_key=True).filter(
        pk=service.vendor_id, is_active=True).first()
    locked = vendor and Service.objects.select_for_update(no_key=True).filter(
        pk=service.pk, is_hidden=False).first()
    if not locked:
        raise _not_bookable()
    list(VendorMember.objects.select_for_update(no_key=True).filter(
        vendor=vendor, user__in=ids).order_by("pk"))
    locked.vendor = vendor
    return locked


def _choose_provider(
    service: Service, starts_at: datetime, member_id, notice: timedelta, moving: Booking | None = None,
):
    """
    The chosen person, or the one `moving` is with, or the one with the fewest bookings that
    day. Raises if not free.
    """
    now = timezone.now()
    if not now < starts_at < now + timedelta(days=MAX_DAYS_AHEAD + 1):
        raise _not_free()
    if starts_at < now + notice:  # a page that was open for a while
        raise VendorError(
            _("This time is too soon to book online: at least %(hours)s hours are needed. Please "
              "choose a later one, or call the business.") % {"hours": notice // timedelta(hours=1)},
            "too_soon", status.HTTP_409_CONFLICT,
        )
    day = starts_at.astimezone(ZoneInfo(service.vendor.timezone)).date()
    free = next((t["provider_ids"] for t in free_times(service, day, moving) if t["starts_at"] == starts_at), [])
    if member_id is not None:
        free = [pk for pk in free if pk == member_id]
    near = timedelta(hours=12)
    members = bookable_members().filter(pk__in=free).select_related("user").annotate(
        load=Count("user__provided_bookings", filter=~Q(user__provided_bookings__status=Status.CANCELLED) & Q(
            user__provided_bookings__starts_at__range=(starts_at - near, starts_at + near)))
    ).order_by("load", "created_at")
    member = (moving and members.filter(user=moving.provider_id).first()) or members.first()
    if member is None:
        raise _not_free()
    return member.user


def cancel_by_customer(booking: Booking) -> Booking:
    with transaction.atomic():
        booking = _lock_confirmed(booking)
        _refuse_if_begun(booking)
        return _cancel(booking, Side.CUSTOMER)


def set_status(booking: Booking, new_status: str, actor=None) -> Booking:
    """The business cancels a booking, or says whether the customer came."""
    with transaction.atomic():
        booking = _lock_confirmed(booking)
        if new_status == Status.CANCELLED:
            return _cancel(booking, Side.BUSINESS, actor)
        if booking.starts_at > timezone.now():
            raise VendorError(
                _("This booking has not begun yet."), "not_begun", status.HTTP_409_CONFLICT
            )
        booking.status = new_status
        booking.save(update_fields=["status"])
        return booking


def _lock_confirmed(booking: Booking) -> Booking:
    """Cancelled, completed and no-show are final."""
    booking = Booking.objects.select_for_update(of=("self",), no_key=True).select_related(
        "vendor", "customer", "provider").get(pk=booking.pk)
    _refuse_unless_confirmed(booking)
    return booking


def _refuse_if_begun(booking: Booking) -> None:
    if booking.starts_at <= timezone.now():
        raise VendorError(
            _("This booking has already begun, so it cannot be moved or cancelled."), "already_begun",
            status.HTTP_409_CONFLICT,
        )


def _refuse_unless_confirmed(booking: Booking) -> None:
    if booking.status != Status.CONFIRMED:
        raise VendorError(
            _("This booking has already been cancelled or completed."), "not_confirmed",
            status.HTTP_409_CONFLICT,
        )


def _record(action: str, booking: Booking, actor, **details) -> None:
    """In the history of the business. What customers do themselves is not recorded."""
    record(
        action, vendor=booking.vendor, actor=actor, target=booking.customer,
        name=booking.service_name, starts_at=booking.starts_at.isoformat(), **details,
        **({} if booking.customer else {"guest": True}),
    )


def _cancel(booking: Booking, side: str, actor=None) -> Booking:
    """`actor` is the member of the team who does it, if any."""
    booking.status = Status.CANCELLED
    booking.cancelled_by = side
    booking.cancelled_at = timezone.now()
    booking.save(update_fields=["status", "cancelled_by", "cancelled_at"])
    if side == Side.BUSINESS:
        _record(Action.BOOKING_CANCELLED, booking, actor)
    send_cancelled(booking, actor)
    return booking


def future_bookings():
    """Confirmed and not over yet."""
    return Booking.objects.filter(status=Status.CONFIRMED, ends_at__gt=timezone.now())


def cancel_all(bookings, side: str, actor=None) -> None:
    """Call inside transaction.atomic()."""
    bookings = bookings.select_for_update(of=("self",), no_key=True).select_related(
        "vendor", "customer", "provider")
    for booking in bookings.order_by("pk"):
        _cancel(booking, side, actor)


def refuse_if_booked(member: VendorMember) -> None:
    """Customers must not lose their bookings by surprise when someone leaves the team."""
    count = future_bookings().filter(vendor=member.vendor_id, provider=member.user_id).count()
    if count:
        raise VendorError(
            _("There are future bookings with this person: %(count)s. Move or cancel them first.")
            % {"count": count},
            "has_bookings", status.HTTP_409_CONFLICT,
        )


def refuse_if_times_change(vendor: Vendor, new_zone: str) -> None:
    """A booking at 10:00 would still be at the same moment, but shown as another time."""
    old, new = ZoneInfo(vendor.timezone), ZoneInfo(new_zone)
    count = sum(
        starts_at.astimezone(old).utcoffset() != starts_at.astimezone(new).utcoffset()
        for starts_at in future_bookings().filter(vendor=vendor).values_list("starts_at", flat=True)
    )
    if count:
        raise VendorError(
            _("The time zone cannot change, because future bookings would be shown at another time "
              "(%(count)s). Cancel them first, or wait until they are over.") % {"count": count},
            "has_bookings", status.HTTP_409_CONFLICT,
        )


def report_affected(member: VendorMember, before: VendorMember, by_platform: bool) -> int:
    """
    The hours or time off of `member` have changed. Returns how many bookings do not fit, and
    emails the owner about those that did before, unless the owner made the change.
    """
    zone = member.vendor.timezone
    affected = [
        b for b in future_bookings().filter(vendor=member.vendor, provider=member.user).order_by("starts_at")
        if not works_at(member, b.starts_at, b.ends_at, zone)
    ]
    new = [b for b in affected if works_at(before, b.starts_at, b.ends_at, zone)]
    if new and (by_platform or not member.is_owner):
        send_affected(member, new)
    return len(affected)


def list_bookings(bookings, upcoming: bool):
    """Upcoming ones, the next first; or past and cancelled ones, the latest first."""
    bookings = bookings.select_related("vendor", "customer", "provider")
    is_upcoming = Q(status=Status.CONFIRMED, ends_at__gt=timezone.now())
    if upcoming:
        return bookings.filter(is_upcoming).order_by("starts_at", "pk")
    return bookings.exclude(is_upcoming).order_by("-starts_at", "-pk")


def bookings_on(bookings, vendor: Vendor, day: date, member_id=None):
    """Those on `day` in the time zone of the business, without cancelled ones."""
    start, end = day_span(day, vendor.timezone)
    bookings = bookings.filter(starts_at__lt=end, ends_at__gt=start).exclude(status=Status.CANCELLED)
    if member_id:
        bookings = bookings.filter(
            provider__in=VendorMember.objects.filter(pk=member_id, vendor=vendor).values("user"))
    return bookings.select_related("vendor", "customer", "provider").order_by("starts_at", "pk")


def mark_conflicts(vendor: Vendor, bookings: list[Booking]) -> None:
    """
    Sets `outside_work_time` and `no_longer_provides` on each. Time off, new hours or a new
    choice of who provides a service do not cancel bookings, so the business must see which
    ones are affected and decide.
    """
    members = {
        m.user_id: m for m in VendorMember.objects.filter(
            vendor=vendor, user__in={b.provider_id for b in bookings}
        ).prefetch_related("working_hours", "time_off")
    }
    provides = set(Service.providers.through.objects.filter(
        service__in={b.service_id for b in bookings}
    ).values_list("service_id", "vendormember__user_id"))
    now = timezone.now()
    for booking in bookings:
        member = members.get(booking.provider_id)
        is_upcoming = booking.status == Status.CONFIRMED and booking.ends_at > now
        booking.no_longer_provides = (
            is_upcoming and (booking.service_id, booking.provider_id) not in provides
        )
        booking.outside_work_time = (
            is_upcoming and not (member and works_at(member, booking.starts_at, booking.ends_at, vendor.timezone))
        )


def erase_guest_phones() -> int:
    """Of bookings that are over: the business does not need them any more."""
    return Booking.objects.filter(ends_at__lt=timezone.now()).exclude(guest_phone="").update(guest_phone="")


def erase_guests(vendor: Vendor) -> None:
    """The business was closed long ago. Guests become like people who deleted their account."""
    vendor.bookings.filter(customer=None).update(guest_name="Deleted user", guest_phone="")


def _export(bookings, with_customer=False, with_provider=False) -> list[dict]:
    return [
        {
            "service": b.service_name, "starts_at": b.starts_at, "ends_at": b.ends_at,
            "price": b.price, "currency": b.currency, "status": b.status,
            "cancelled_by": b.cancelled_by, "created_at": b.created_at, "business": b.vendor.name,
            **({"customer": b.customer_name} if with_customer else {}),
            **({"provider": b.provider.get_full_name()} if with_provider else {}),
        }
        for b in bookings.select_related("vendor", "customer", "provider")
    ]


def export_vendor_bookings(vendor: Vendor) -> list[dict]:
    return _export(vendor.bookings.all(), with_customer=True, with_provider=True)


def export_user_bookings(user) -> dict:
    """The names of the customers belong to the business, so they are left out."""
    return {
        "bookings": _export(user.bookings.all(), with_provider=True),
        "bookings_as_provider": _export(user.provided_bookings.all()),
    }
