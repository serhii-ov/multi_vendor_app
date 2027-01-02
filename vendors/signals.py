from django.dispatch import Signal

# Sent by export_vendor(). Receivers return a dict to add to the data export of the
# business. Argument: vendor.
vendor_exporting = Signal()

# Sent by the retention rules, in their transaction, when a business that was closed long
# ago is erased, so other apps can delete what they hold about it. Argument: vendor.
vendor_erasing = Signal()

# Sent before a member is suspended, removed or leaves, in the same transaction. A receiver
# can refuse by raising VendorError. Not sent when the whole business closes or the person
# deletes their account. Argument: member.
member_leaving = Signal()

# Sent when a business closes, in the same transaction. Arguments: vendor, actor.
vendor_closing = Signal()

# Sent by apply_retention_rules(), in its transaction. Receivers delete what their app no
# longer needs and return {what: number of rows}.
retention_applying = Signal()

# Sent when the team changes the currency of its business, in the same transaction. A
# receiver can refuse by raising VendorError. Argument: vendor, with the new currency.
currency_changing = Signal()

# Sent when a business gets another time zone, in the same transaction. A receiver can refuse
# by raising VendorError. Arguments: vendor, as it was, and the new timezone.
timezone_changing = Signal()

# Sent after the hours or time off of a member have changed, in the same transaction.
# Receivers return how many bookings do not fit any more. Arguments: member and before, the
# same member with the old hours and time off, and by_platform: an administrator did it.
work_time_changed = Signal()
