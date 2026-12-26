from django.conf import settings
from django.db import models


class TwoFactor(models.Model):
    """Codes from an authenticator app (TOTP). Counts only once confirmed_at is set."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="two_factor"
    )
    secret = models.CharField(max_length=64)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    last_step = models.BigIntegerField(default=0)  # so that a code works only once
    recovery_codes = models.JSONField(default=list)  # hashes; a used one is removed

    class Meta:
        verbose_name = "two-factor login"
        verbose_name_plural = "two-factor logins"

    def __str__(self):
        return str(self.user)
