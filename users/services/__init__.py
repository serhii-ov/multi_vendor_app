"""
Registration flow:

1. start_registration()   -> PendingRegistration created, 6-digit code sent by SMS
2. verify_phone_code()    -> code checked, confirmation link sent by email
3. confirm_email()        -> link opened and password entered, CustomUser created with
                             is_phone_verified = is_email_verified = True
                             and terms_accepted_at = now

Modules:
    config               settings.REGISTRATION with defaults
    exceptions           RegistrationError
    tokens               SMS code and email token generation/hashing
    guards               shared checks and row locking
    phone_verification   sending, resending and verifying the SMS code
    email_verification   sending and resending the confirmation email
    registration         starting a sign-up and creating the user
    maintenance          cleanup of expired sign-ups
    login                limit on failed logins, ending all sessions (not part of the sign-up)
    avatar               processing and deleting profile photos
    sms_limits           limits on SMS codes per number and in total
    two_factor           codes from an authenticator app, recovery codes
    export               data export for the user
    mail                 sending a templated email
    password             changing and resetting a password (not part of the sign-up)
    contact_change       changing the email or phone number of an account
    blocking             blocking a person who breaks the rules
    account              account deletion by the user (not part of the sign-up)
"""

from .account import delete_account
from .avatar import (
    clean_old_photos, delete_photo_later, delete_unused_photos, process_avatar, unused_photos,
)
from .blocking import DELETED, block_user, unblock_user
from .contact_change import (
    cancel_contact_changes, confirm_contact_change, purge_contact_changes, start_contact_change,
)
from .email_verification import build_confirm_url, resend_confirmation_email
from .exceptions import RegistrationError
from .export import export_account
from .login import end_all_sessions, forget_failed_logins, login_succeeded, start_login
from .maintenance import purge_expired_registrations
from .password import get_user_for_reset, request_password_reset, set_password
from .phone_verification import resend_phone_code, verify_phone_code
from .registration import confirm_email, start_registration
from .sms_limits import purge_phone_quotas
from .two_factor import (
    check_second_factor,
    disable_two_factor,
    enable_two_factor,
    renew_recovery_codes,
    set_up_two_factor,
    two_factor_of,
)

__all__ = [
    "DELETED",
    "RegistrationError",
    "block_user",
    "build_confirm_url",
    "cancel_contact_changes",
    "check_second_factor",
    "clean_old_photos",
    "confirm_contact_change",
    "confirm_email",
    "delete_account",
    "delete_photo_later",
    "delete_unused_photos",
    "disable_two_factor",
    "enable_two_factor",
    "end_all_sessions",
    "export_account",
    "forget_failed_logins",
    "get_user_for_reset",
    "login_succeeded",
    "process_avatar",
    "purge_contact_changes",
    "purge_expired_registrations",
    "purge_phone_quotas",
    "renew_recovery_codes",
    "request_password_reset",
    "resend_confirmation_email",
    "resend_phone_code",
    "set_password",
    "set_up_two_factor",
    "start_contact_change",
    "start_login",
    "start_registration",
    "two_factor_of",
    "unblock_user",
    "unused_photos",
    "verify_phone_code",
]
