from django.dispatch import Signal

# Sent by export_vendor(). Receivers return a dict to add to the data export of the
# business. Argument: vendor.
vendor_exporting = Signal()

# Sent by the retention rules, in their transaction, when a business that was closed long
# ago is erased, so other apps can delete what they hold about it. Argument: vendor.
vendor_erasing = Signal()
