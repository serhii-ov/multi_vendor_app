from django.conf import settings
from django.db import models


class ContactChange(models.Model):
    """
    A new email or phone number that still has to be confirmed with a code. Until then the
    account keeps the old one. `new_value` is empty when nothing is waiting; the row then
    stays for a day only to count the codes sent.
    """

    class Kind(models.TextChoices):
        EMAIL = "email"
        PHONE = "phone"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="contact_changes"
    )
    kind = models.CharField(max_length=5, choices=Kind.choices)
    new_value = models.CharField(max_length=254, blank=True, default="")
    code_hash = models.CharField(max_length=64, blank=True, default="")
    sent_at = models.DateTimeField(null=True)
    attempts = models.PositiveSmallIntegerField(default=0)

    window_start = models.DateTimeField()
    sent = models.PositiveSmallIntegerField(default=0)  # codes since window_start

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "kind"], name="users_contact_change_unique"),
        ]

    def __str__(self):
        return f"{self.kind} of {self.user_id}"
