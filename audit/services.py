"""Writing and reading the history. Call record() in the transaction of the change itself."""

from .models import AuditEvent

ACCOUNT = "account."
Action = AuditEvent.Action


def record(action, *, actor=None, vendor=None, target=None, **details) -> AuditEvent:
    return AuditEvent.objects.create(
        action=action, actor=actor, vendor=vendor, target=target, details=details
    )


def vendor_history(vendor):
    return AuditEvent.objects.filter(vendor=vendor).select_related("actor", "target")


def account_activity(user):
    return AuditEvent.objects.filter(
        actor=user, action__startswith=ACCOUNT
    ).select_related("actor", "target")


def forget_user(user) -> None:
    """
    The user is deleting their account. Their own activity goes; what they did in a
    business stays, without a name or email address.
    """
    account_activity(user).delete()
    forget_email(user.email)


def forget_email(email: str) -> None:
    """Remove the address from the invitations in the history of businesses."""
    for event in AuditEvent.objects.filter(details__email=email):
        details = {key: value for key, value in event.details.items() if key != "email"}
        AuditEvent.objects.filter(pk=event.pk).update(details=details)


def delete_old_events(account_before, business_before) -> dict[str, int]:
    events = AuditEvent.objects
    old_account = events.filter(action__startswith=ACCOUNT, created_at__lt=account_before)
    old_business = events.exclude(action__startswith=ACCOUNT).filter(created_at__lt=business_before)
    return {
        "account activity": old_account.delete()[0],
        "business history": old_business.delete()[0],
    }
