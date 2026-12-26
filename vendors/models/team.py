"""Who works in a business, and who is invited to."""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from common.validators import normalize_email
from .vendor import Vendor


class VendorMember(models.Model):
    """A user's place in one business. The owner is a member too."""

    class Role(models.TextChoices):
        OWNER = "owner", _("Owner")
        ADMIN = "admin", _("Admin")
        STAFF = "staff", _("Staff")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    vendor = models.ForeignKey(Vendor, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="vendor_memberships"
    )
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.STAFF)
    job_title = models.CharField(_("job title"), max_length=100, blank=True, default="")
    suspended_at = models.DateTimeField(
        _("suspended at"), null=True, blank=True,
        help_text=_("A suspended member has no access, but keeps the role and work time."),
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(fields=["vendor", "user"], name="vendors_member_unique"),
            models.UniqueConstraint(
                fields=["vendor"], condition=Q(role="owner"), name="vendors_one_owner"
            ),
            models.CheckConstraint(
                condition=~Q(role="owner") | Q(suspended_at=None),
                name="vendors_owner_not_suspended",
            ),
        ]

    def __str__(self):
        return f"{self.user} - {self.vendor} ({self.role})"

    @property
    def is_owner(self) -> bool:
        return self.role == self.Role.OWNER

    @property
    def is_manager(self) -> bool:
        """Owner or admin: may edit the business, invite people and see everyone's work time."""
        return self.role in (self.Role.OWNER, self.Role.ADMIN)

    @property
    def is_suspended(self) -> bool:
        return self.suspended_at is not None

    def can_manage(self, other: "VendorMember") -> bool:
        """Whether this member may edit, suspend or remove `other`, a colleague."""
        if other.pk == self.pk:
            return False
        return self.is_owner or (self.is_manager and other.role == self.Role.STAFF)


class StaffInvitation(models.Model):
    """
    A pending invitation; the row is deleted once it is answered or cancelled.

    It is addressed to an email rather than a user, so people without an account
    can be invited: they see it after registering with that email.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    vendor = models.ForeignKey(Vendor, on_delete=models.CASCADE, related_name="invitations")
    email = models.EmailField(db_index=True)
    job_title = models.CharField(_("job title"), max_length=100, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["vendor", "email"], name="vendors_invitation_unique"),
        ]

    def __str__(self):
        return f"{self.email} - {self.vendor}"

    def save(self, *args, **kwargs):
        self.email = normalize_email(self.email)
        super().save(*args, **kwargs)
