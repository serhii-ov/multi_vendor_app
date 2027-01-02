"""
From user to vendor:

1. create_vendor()       -> business created, the user becomes its owner
2. invite_staff()        -> invitation created and emailed
3. accept_invitation()   -> the invited person joins the team
4. set_working_hours()   -> each member sets their own week

Modules:
    exceptions   VendorError
    vendor       creating, editing and closing a business
    blocking     closing a business that breaks the rules
    roles        admins, suspension, transferring the ownership
    team         invitations, joining and leaving
    work_time    the regular week, and overlaps with other businesses
    verification checking the company behind a business
    export       data exports
    retention    deleting old data
    account      cleanup when a user deletes their account
"""

from .account import forget_user
from .blocking import block_vendor, owner_of, unblock_vendor
from .exceptions import VendorError
from .export import export_user_data, export_vendor
from .retention import apply_retention_rules
from .roles import change_role, restore_member, suspend_member, transfer_ownership
from .team import (
    accept_invitation,
    cancel_invitation,
    change_job_title,
    decline_invitation,
    invitations_for,
    invite_staff,
    pending_invitations,
    remove_member,
)
from .vendor import close_vendor, create_vendor, update_vendor
from .verification import review_company, same_company, submit_company, verification_of
from .work_time import (
    add_time_off, conflict_message, find_conflicting_vendor, report_work_time, set_working_hours, work_time_of,
)

__all__ = [
    "VendorError",
    "add_time_off",
    "accept_invitation",
    "apply_retention_rules",
    "block_vendor",
    "cancel_invitation",
    "change_job_title",
    "change_role",
    "close_vendor",
    "conflict_message",
    "create_vendor",
    "decline_invitation",
    "export_user_data",
    "export_vendor",
    "find_conflicting_vendor",
    "forget_user",
    "invitations_for",
    "invite_staff",
    "owner_of",
    "pending_invitations",
    "remove_member",
    "report_work_time",
    "restore_member",
    "review_company",
    "same_company",
    "set_working_hours",
    "submit_company",
    "suspend_member",
    "transfer_ownership",
    "unblock_vendor",
    "update_vendor",
    "verification_of",
    "work_time_of",
]
