from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from common.links import page_link
from outbox.services import queue_email
from vendors.models import Vendor

from .models import Complaint


def complain(vendor: Vendor, reporter, data: dict) -> Complaint:
    """`reporter` is None for someone who is not logged in."""
    with transaction.atomic():
        complaint = Complaint.objects.create(vendor=vendor, reporter=reporter, **data)
        if settings.COMPANY_REVIEW_EMAIL:
            url = reverse("admin:complaints_complaint_change", args=[complaint.pk])
            queue_email(
                settings.COMPANY_REVIEW_EMAIL,
                _("Complaint about %(name)s") % {"name": vendor.name},
                _("Read it in the admin site, under Complaints.") + page_link(url),
            )
        return complaint


def delete_old_complaints() -> int:
    """Those we have dealt with long ago."""
    before = timezone.now() - settings.RETENTION["CLOSED_COMPLAINT"]
    return Complaint.objects.filter(closed_at__lt=before).delete()[0]


def export_complaints(user) -> list[dict]:
    return [
        {"business": c.vendor.name, "reason": c.reason, "text": c.text, "created_at": c.created_at}
        for c in user.complaints.select_related("vendor")
    ]
