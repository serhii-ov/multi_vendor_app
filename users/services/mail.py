from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string


def send_user_mail(user, subject: str, template: str, context: dict | None = None, to: str | None = None) -> str:
    """To the user's own address, unless `to` is given. Returns the text of the email."""
    body = render_to_string(f"users/emails/{template}.txt", {"first_name": user.first_name, **(context or {})})
    send_mail(
        subject=subject,
        message=body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[to or user.email],
    )
    return body
