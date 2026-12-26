from django.core.mail.backends.base import BaseEmailBackend


class ReadableConsoleEmailBackend(BaseEmailBackend):
    """
    Development: prints the plain-text body of each email.

    Django's own console backend prints the encoded message, where long lines
    are split and "=" becomes "=3D", so links copied from it do not work.
    """

    def send_messages(self, email_messages):
        for message in email_messages:
            print(f"[Email to {', '.join(message.to)}] {message.subject}\n{message.body}", flush=True)
        return len(email_messages)
