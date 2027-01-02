from django.conf import settings


def page_link(path: str) -> str:
    """
    For emails: the address of a page of the site, on a line of its own. Pages ask for the
    login if it is needed. Empty without settings.FRONTEND_URL.
    """
    return f"\n{settings.FRONTEND_URL}/{path.lstrip('/')}" if settings.FRONTEND_URL else ""
