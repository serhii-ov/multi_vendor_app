"""Whether the site works, for a service that asks every few minutes and calls us if not."""

from datetime import timedelta

from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from .services import is_stuck

TOO_LONG = timedelta(minutes=10)


class HealthSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["ok", "emails_waiting"])


class HealthView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    @extend_schema(responses={200: HealthSerializer, 503: HealthSerializer})
    def get(self, request):
        """Answers 503 if emails are not being sent, and 500 if the database does not answer."""
        stuck = settings.EMAILS_IN_BACKGROUND and is_stuck(TOO_LONG)
        return Response({"status": "emails_waiting" if stuck else "ok"}, status=503 if stuck else 200)
