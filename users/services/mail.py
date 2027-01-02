from django.template.loader import render_to_string

from outbox.services import queue_email


def send_user_mail(
    user, subject: str, template: str, context: dict | None = None, to: str | None = None, **options,
) -> str:
    """
    To the user's own address, unless `to` is given. `options`: see queue_email(). Returns the text of the email. Call inside
    the transaction of the change: the email is sent soon after it.
    """
    body = render_to_string(f"users/emails/{template}.txt", {"first_name": user.first_name, **(context or {})})
    queue_email(to or user.email, subject, body, urgent=True, **options)
    return body
