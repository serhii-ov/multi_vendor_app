"""
Pluggable SMS sending, chosen with settings.SMS_BACKEND (dotted path), like
Django's EMAIL_BACKEND.
"""

import logging

from django.conf import settings
from django.utils.module_loading import import_string

logger = logging.getLogger(__name__)


class SMSDeliveryError(Exception):
    pass


class BaseSMSBackend:
    def send(self, to: str, body: str) -> None:
        raise NotImplementedError


class ConsoleSMSBackend(BaseSMSBackend):
    """Development: prints the message to the log instead of sending it."""

    def send(self, to: str, body: str) -> None:
        logger.warning("SMS to %s: %s", to, body)
        print(f"[SMS to {to}] {body}")


class LocMemSMSBackend(BaseSMSBackend):
    """Tests: keeps messages in memory (users.sms.outbox)."""

    def send(self, to: str, body: str) -> None:
        outbox.append({"to": to, "body": body})


outbox: list[dict] = []


class TwilioSMSBackend(BaseSMSBackend):
    def __init__(self):
        from twilio.rest import Client

        self.client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
        self.from_number = settings.TWILIO_FROM_NUMBER

    def send(self, to: str, body: str) -> None:
        from twilio.base.exceptions import TwilioException

        try:
            self.client.messages.create(to=to, from_=self.from_number, body=body)
        except TwilioException as exc:
            logger.exception("Twilio failed to send SMS to %s", to)
            raise SMSDeliveryError(str(exc)) from exc


def send_sms(to: str, body: str) -> None:
    backend_cls = import_string(settings.SMS_BACKEND)
    backend_cls().send(to, body)
