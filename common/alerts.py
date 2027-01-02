"""Emails to ALERT_EMAIL when something breaks, so that errors do not wait for a complaint."""

import logging
import sys
import traceback
from threading import Lock, Thread
from time import monotonic

from django.conf import settings
from django.core.mail import send_mail

PAUSE = 60 * 60  # seconds between two emails about the same error
MAX_PER_HOUR = 10  # of all errors, of each process


def send_alert(subject: str, body: str) -> None:
    """At once and not through the queue, which may be what is broken."""
    if settings.ALERT_EMAIL:
        send_mail(f"[Booking] {subject}"[:200], body, settings.DEFAULT_FROM_EMAIL, [settings.ALERT_EMAIL])


class AlertHandler(logging.Handler):
    """
    Says where an error happened. Texts of errors can contain personal data, such as an email
    address or phone number, so they stay in the log of the server.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._sent: dict[str, float] = {}  # when, by error
        self._lock = Lock()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if not settings.ALERT_EMAIL:
                return
            subject, body = describe(record)
            if self._is_new(subject):
                # Nobody should wait for the mail server
                Thread(target=self._send, args=(subject, body), name="alert").start()
        except Exception:
            self.handleError(record)

    def _is_new(self, error: str) -> bool:
        now = monotonic()
        with self._lock:
            self._sent = {key: at for key, at in self._sent.items() if now - at < PAUSE}
            if error in self._sent or len(self._sent) >= MAX_PER_HOUR:
                return False
            self._sent[error] = now
            return True

    @staticmethod
    def _send(subject: str, body: str) -> None:
        try:
            send_alert(subject, body)
        except Exception as exc:  # logging it would lead back here
            print(f"The alert was not sent: {type(exc).__name__}: {exc}", file=sys.stderr)


def describe(record: logging.LogRecord) -> tuple[str, str]:
    """Subject and text. The same error always has the same subject."""
    lines = [f"{record.name}, {record.pathname}:{record.lineno}"]
    title = str(record.msg)
    request = getattr(record, "request", None)
    if request is not None:
        match = getattr(request, "resolver_match", None)
        title = f"{getattr(record, 'status_code', 500)} at {match.route if match else 'an unknown address'}"
        lines.append(f"Method: {request.method}")
    error = record.exc_info and record.exc_info[1]
    if error:
        frames = traceback.extract_tb(error.__traceback__)
        title = f"{type(error).__name__}, {title}"
        lines += ["", *(line.rstrip() for line in traceback.format_list(frames))]
    lines += [
        "", "The full text is in the log of the server: journalctl -u 'booking-*' --since -2h",
        "The same error is reported once an hour at most.",
    ]
    return title, "\n".join(lines)
