import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class AuditEvent(models.Model):
    """
    Who did what, and when. Events are only added: there is no way to edit them in the
    app, the API or the admin. They are deleted by the retention rules.

    People are linked, not copied, so an erased account becomes "Deleted user" here too.
    """

    class Action(models.TextChoices):
        VENDOR_CREATED = "vendor.created"
        VENDOR_UPDATED = "vendor.updated"
        VENDOR_CLOSED = "vendor.closed"
        VENDOR_REOPENED = "vendor.reopened"
        VENDOR_EXPORTED = "vendor.exported"
        COMPANY_SUBMITTED = "company.submitted"
        COMPANY_APPROVED = "company.approved"
        COMPANY_REJECTED = "company.rejected"
        INVITATION_SENT = "invitation.sent"
        INVITATION_CANCELLED = "invitation.cancelled"
        INVITATION_ACCEPTED = "invitation.accepted"
        INVITATION_DECLINED = "invitation.declined"
        TITLE_CHANGED = "member.title_changed"
        ROLE_CHANGED = "member.role_changed"
        MEMBER_SUSPENDED = "member.suspended"
        MEMBER_RESTORED = "member.restored"
        MEMBER_REMOVED = "member.removed"
        MEMBER_LEFT = "member.left"
        OWNERSHIP_TRANSFERRED = "ownership.transferred"
        SERVICE_CREATED = "service.created"
        SERVICE_UPDATED = "service.updated"
        SERVICE_HIDDEN = "service.hidden"
        SERVICE_SHOWN = "service.shown"
        BOOKING_CANCELLED = "booking.cancelled"  # these two: by the business
        BOOKING_MOVED = "booking.moved"
        REVIEW_ANSWERED = "review.answered"
        REVIEW_REPORTED = "review.reported"
        REVIEW_REMOVED = "review.removed"  # these two: by the platform
        ANSWER_REMOVED = "review.answer_removed"
        # Without a business: only the user sees these
        LOGIN = "account.login"
        LOGOUT_ALL = "account.logout_all"
        PASSWORD_CHANGED = "account.password_changed"
        PASSWORD_RESET = "account.password_reset"
        TWO_FACTOR_ENABLED = "account.two_factor_enabled"
        TWO_FACTOR_DISABLED = "account.two_factor_disabled"
        RECOVERY_CODES_CHANGED = "account.recovery_codes_changed"
        EMAIL_CHANGED = "account.email_changed"
        PHONE_CHANGED = "account.phone_changed"
        ACCOUNT_EXPORTED = "account.exported"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    action = models.CharField(max_length=40, choices=Action.choices)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+",
        help_text="Empty: the platform itself, or an administrator in the admin site.",
    )
    target = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    vendor = models.ForeignKey(
        "vendors.Vendor", null=True, on_delete=models.SET_NULL, related_name="+"
    )
    details = models.JSONField(default=dict)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["vendor", "-created_at"]),
            models.Index(fields=["actor", "-created_at"]),
            models.Index(fields=["created_at"]),
        ]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.action}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise TypeError("Audit events cannot be changed.")
        super().save(*args, **kwargs)
