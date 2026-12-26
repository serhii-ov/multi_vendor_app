"""
JWTs that can be revoked all at once.

Each token carries the user's session_version. services.end_all_sessions() raises the
number, so older tokens no longer match. A password change is covered separately by
CHECK_REVOKE_TOKEN in settings.
"""

from django.utils.translation import gettext_lazy as _
from drf_spectacular.contrib.rest_framework_simplejwt import SimpleJWTScheme
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed
from rest_framework_simplejwt.tokens import RefreshToken

CLAIM = "session_version"


class SessionRefreshToken(RefreshToken):
    """Its access tokens get a copy of the claim."""

    @classmethod
    def for_user(cls, user):
        token = super().for_user(user)
        token[CLAIM] = user.session_version
        return token


def ensure_session_active(token, user) -> None:
    if token.get(CLAIM, 0) != user.session_version:
        raise AuthenticationFailed(_("This session has been ended."), code="session_ended")


class SessionJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        ensure_session_active(validated_token, user)
        return user


class SessionJWTScheme(SimpleJWTScheme):
    """Keeps the "Authorize" button in Swagger."""

    target_class = "users.sessions.SessionJWTAuthentication"
