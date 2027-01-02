"""Making, cancelling and finishing bookings. Access is checked in the views."""

from datetime import datetime, timedelta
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

from .emails import send_cancelled, send_created
from .free_times import MAX_DAYS_AHEAD, free_times, works_at
from .models import Booking

Status = Booking.Status
Side = Booking.Side


def create_booking(customer, service: Service, starts_at: datetime, member_id=None, price=None) -> Booking:
    """
    Book `service`, with any free person if `member_id` is None. `price` is the one the
    customer saw: if it has changed since, nothing is booked.
    """
    return _create(service, starts_at, member_id, price=price, customer=customer)


def enter_booking(
    service: Service, starts_at: datetime, name: str, phone: str = "", member_id=None, actor=None,
) -> Booking:
    """The business books a free time for someone without an account, who called or came by."""
    return _create(service, starts_at, member_id, actor=actor, guest_name=name, guest_phone=phone)


def _create(service, starts_at, member_id, price=None, actor=None, **customer) -> Booking:
    """`customer` are the fields that say who comes: `customer`, or `guest_name` and `guest_phone`."""
    try:
        with transaction.atomic():
            service = _lock_calendar(customer.get("customer"), service)
            if price is not None and price != service.price:
                raise VendorError(
                    _("The price has changed. Reload the page to see the new one."),
                    "price_changed", status.HTTP_409_CONFLICT,
                )
            provider = _choose_provider(service, starts_at, member_id)
            ends_at = starts_at + timedelta(minutes=service.duration_minutes)
            booking = Booking.objects.create(
                vendor=service.vendor, service=service, provider=provider,
                starts_at=starts_at, ends_at=ends_at,
                blocked_until=ends_at + timedelta(minutes=service.break_minutes),
                service_name=service.name, price=service.price, currency=service.vendor.currency,
                **customer,
            )
            send_created(booking, actor)
            return booking
    except IntegrityError as exc:
        # The database has the last word, should the locks ever miss something.
        if "bookings_no_double_booking" in str(exc):
            raise _not_free() from exc
        raise


def _not_free() -> VendorError:
    return VendorError(
        _("This time is no longer free. Please choose another one."), "not_free",
        status.HTTP_409_CONFLICT,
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
        raise VendorError(
            _("This service can no longer be booked."), "not_bookable", status.HTTP_409_CONFLICT
        )
    list(VendorMember.objects.select_for_update(no_key=True).filter(
        vendor=vendor, user__in=ids).order_by("pk"))
    locked.vendor = vendor
    return locked


def _choose_provider(service: Service, starts_at: datetime, member_id):
    """The chosen person, or the one with the fewest bookings that day. Raises if not free."""
    now = timezone.now()
    if not now < starts_at < now + timedelta(days=MAX_DAYS_AHEAD + 1):
        raise _not_free()
    day = starts_at.astimezone(ZoneInfo(service.vendor.timezone)).date()
    free = next((t["provider_ids"] for t in free_times(service, day) if t["starts_at"] == starts_at), [])
    if member_id is not None:
        free = [pk for pk in free if pk == member_id]
    near = timedelta(hours=12)
    member = bookable_members().filter(pk__in=free).select_related("user").annotate(
        load=Count("user__provided_bookings", filter=~Q(user__provided_bookings__status=Status.CANCELLED) & Q(
            user__provided_bookings__starts_at__range=(starts_at - near, starts_at + near)))
    ).order_by("load", "created_at").first()
    if member is None:
        raise _not_free()
    return member.user


def cancel_by_customer(booking: Booking) -> Booking:
    with transaction.atomic():
        booking = _lock_confirmed(booking)
        if booking.starts_at <= timezone.now():
            raise VendorError(
                _("This booking has already begun, so it cannot be cancelled."), "already_begun",
                status.HTTP_409_CONFLICT,
            )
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
    if booking.status != Status.CONFIRMED:
        raise VendorError(
            _("This booking has already been cancelled or completed."), "not_confirmed",
            status.HTTP_409_CONFLICT,
        )
    return booking


def _cancel(booking: Booking, side: str, actor=None) -> Booking:
    """`actor` is the member of the team who does it, if any."""
    booking.status = Status.CANCELLED
    booking.cancelled_by = side
    booking.cancelled_at = timezone.now()
    booking.save(update_fields=["status", "cancelled_by", "cancelled_at"])
    if side == Side.BUSINESS:
        record(
            Action.BOOKING_CANCELLED, vendor=booking.vendor, actor=actor, target=booking.customer,
            name=booking.service_name, starts_at=booking.starts_at.isoformat(),
            **({} if booking.customer else {"guest": True}),
        )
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
            _("There are future bookings with this person: %(count)s. Cancel them first.")
            % {"count": count},
            "has_bookings", status.HTTP_409_CONFLICT,
        )


def list_bookings(bookings, upcoming: bool):
    """Upcoming ones, the next first; or past and cancelled ones, the latest first."""
    bookings = bookings.select_related("vendor", "customer", "provider")
    is_upcoming = Q(status=Status.CONFIRMED, ends_at__gt=timezone.now())
    if upcoming:
        return bookings.filter(is_upcoming).order_by("starts_at", "pk")
    return bookings.exclude(is_upcoming).order_by("-starts_at", "-pk")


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
