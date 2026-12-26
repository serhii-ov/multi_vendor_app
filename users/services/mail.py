from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string


def send_user_mail(user, subject: str, template: str, context: dict | None = None) -> None:
    send_mail(
        subject=subject,
        message=render_to_string(
            f"users/emails/{template}.txt", {"first_name": user.first_name, **(context or {})}
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
    )
