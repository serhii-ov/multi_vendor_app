"""
Pluggable SMS sending, chosen with settings.SMS_BACKEND (dotted path), like
Django's EMAIL_BACKEND.
"""

import logging

from django.conf import settings
from django.utils.module_loading import import_string

logger = logging.getLogger(__name__)

TIMEOUT = 10  # seconds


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
        from twilio.http.http_client import TwilioHttpClient
        from twilio.rest import Client

        # Without a limit of its own, a request could wait for Twilio for ever.
        self.client = Client(
            settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN,
            http_client=TwilioHttpClient(timeout=TIMEOUT),
        )
        self.from_number = settings.TWILIO_FROM_NUMBER

    def send(self, to: str, body: str) -> None:
        from requests import RequestException
        from twilio.base.exceptions import TwilioException

        try:
            self.client.messages.create(to=to, from_=self.from_number, body=body)
        except (TwilioException, RequestException) as exc:
            logger.exception("Twilio failed to send SMS to %s", to)
            raise SMSDeliveryError(str(exc)) from exc


def send_sms(to: str, body: str) -> None:
    backend_cls = import_string(settings.SMS_BACKEND)
    backend_cls().send(to, body)
