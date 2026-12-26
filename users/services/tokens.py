"""Generating and hashing the SMS code and the email token."""

import hashlib
import hmac
import secrets

from django.conf import settings


def generate_phone_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_phone_code(registration_id, code: str) -> str:
    msg = f"{registration_id}:{code}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), msg, hashlib.sha256).hexdigest()


def check_phone_code(registration_id, code: str, expected_hash: str) -> bool:
    return hmac.compare_digest(expected_hash, hash_phone_code(registration_id, code))


def generate_email_token() -> str:
    return secrets.token_urlsafe(32)


def hash_email_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
