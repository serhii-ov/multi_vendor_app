import { useState, type SubmitEvent } from "react";
import { browserTimezone, CURRENCIES, TIMEZONE_OPTIONS, withCurrent } from "../options";
import { ErrorMessage, Field, SelectField, text, TextAreaField, useAction } from "../ui";
import type { Vendor, VendorInput } from "../vendorsApi";

/** Creates a business, or edits `vendor` if it is given. */
export function VendorForm({ vendor, onSave, onCancel }: {
  vendor?: Vendor;
  onSave: (input: VendorInput) => Promise<void>;
  onCancel?: () => void;
}) {
  const { pending, error, run } = useAction();
  const [saved, setSaved] = useState(false);
  const errors = error?.fields ?? {};
  const timezone = vendor?.timezone ?? browserTimezone();

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void run(() => onSave({
      name: text(form, "name"),
      description: text(form, "description"),
      email: text(form, "email"),
      phone_number: text(form, "phone_number"),
      address: text(form, "address"),
      timezone: text(form, "timezone"),
      currency: text(form, "currency"),
    })).then(setSaved);
  }

  return (
    <form onSubmit={submit} onChange={() => setSaved(false)}>
      <ErrorMessage error={error} />
      <Field label="Name" name="name" maxLength={150} defaultValue={vendor?.name} error={errors.name}
        hint={vendor?.is_verified
          ? "If you change the name, the “Verified” badge disappears until we have checked it." : undefined} />
      <TextAreaField label="Description (optional)" name="description" maxLength={2000}
        defaultValue={vendor?.description} error={errors.description} />
      <div className="row">
        <Field label="Contact email (optional)" name="email" type="email" maxLength={254} required={false}
          defaultValue={vendor?.email} error={errors.email} />
        <Field label="Contact phone (optional)" name="phone_number" type="tel" maxLength={32} required={false}
          hint="With the country code, e.g. +380501234567"
          defaultValue={vendor?.phone_number} error={errors.phone_number} />
      </div>
      <Field label="Address (optional)" name="address" maxLength={300} required={false} autoComplete="street-address"
        hint="Where customers come to. Anyone can see it on the public page."
        defaultValue={vendor?.address} error={errors.address} />
      <div className="row">
        <SelectField label="Time zone" name="timezone" options={withCurrent(TIMEZONE_OPTIONS, timezone)}
          hint={`Working hours of the whole team are in this time zone.${vendor ? " It cannot change while there are future bookings." : ""}`}
          defaultValue={timezone} error={errors.timezone} />
        <SelectField label="Currency" name="currency" required
          hint={vendor && "Prices of services are not converted: 100 stays 100."}
          options={vendor ? withCurrent(CURRENCIES, vendor.currency) : [["", "Choose…"], ...CURRENCIES]}
          defaultValue={vendor?.currency ?? ""} error={errors.currency} />
      </div>
      <div className="actions">
        <button disabled={pending}>{pending ? "Saving…" : vendor ? "Save changes" : "Create business"}</button>
        {onCancel && (
          <button type="button" className="secondary" disabled={pending} onClick={onCancel}>Cancel</button>
        )}
      </div>
      {saved && <p className="message" role="status">Changes saved.</p>}
    </form>
  );
}
