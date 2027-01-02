"""Everything the platform stores about a user, for the user."""

from django.db import transaction
from django.utils import timezone

from audit.models import AuditEvent
from audit.services import Action, record
from users.signals import account_exporting

from .two_factor import two_factor_of

PROFILE = [
    "id", "email", "phone_number", "first_name", "last_name", "timezone", "language", "wants_review_emails",
    "is_email_verified", "is_phone_verified", "terms_accepted_at", "terms_version",
    "created_at", "updated_at",
]


def export_account(user) -> dict:
    with transaction.atomic():
        record(Action.ACCOUNT_EXPORTED, actor=user)
        data = {
            "exported_at": timezone.now(),
            "profile": {
                **{field: getattr(user, field) for field in PROFILE},
                "avatar": user.avatar.url if user.avatar else None,
                "two_factor_login": two_factor_of(user) is not None,
            },
            "activity": list(
                AuditEvent.objects.filter(actor=user)
                .values("created_at", "action", "vendor__name", "details")
            ),
        }
        for _receiver, part in account_exporting.send(sender=type(user), user=user):
            data.update(part)
    return data
