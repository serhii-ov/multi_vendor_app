import { useState, type SubmitEvent } from "react";
import { bookingsApi, type VendorBooking } from "../bookingsApi";
import { priceToPay } from "../format";
import { formatInZone } from "../time";
import { Field, LoadStatus, SelectField, text, useLoad } from "../ui";
import { vendorsApi, type Membership } from "../vendorsApi";
import { TimePicker } from "./TimePicker";

/** The business books a free time for a customer who called. Staff can only book themselves. */
export function EnterBooking({ me, onEntered, onCancel }: {
  me: Membership;
  onEntered: (booking: VendorBooking) => void;
  onCancel: () => void;
}) {
  const { data: vendor, error, reload } = useLoad(() => vendorsApi.publicPage(me.vendor.id));
  const [serviceId, setServiceId] = useState("");
  if (!vendor) return <LoadStatus error={error} reload={reload} />;

  const isManager = me.role !== "staff";
  const canEnter = (memberId: string) => isManager || memberId === me.member_id;
  const services = vendor.services.filter((service) => service.provider_ids.some(canEnter));
  const service = services.find(({ id }) => id === serviceId) ?? services[0];
  const cancel = (
    <div className="actions">
      <button type="button" className="secondary" onClick={onCancel}>Close</button>
    </div>
  );
  if (!service) {
    return (
      <>
        <p>{isManager ? "No visible service has anyone who provides it yet." : "You do not provide any visible service yet."}</p>
        {cancel}
      </>
    );
  }
  return (
    <div className="free-times">
      <h2>Add a booking</h2>
      <SelectField label="Service" value={service.id} onChange={(event) => setServiceId(event.target.value)}
        options={services.map((s): [string, string] => [s.id, s.name])} />
      <TimePicker key={service.id} vendor={vendor} times={bookingsApi.timesForTeam(vendor.id, service.id)} anyone={isManager}
        providers={vendor.staff.filter(({ id }) => service.provider_ids.includes(id) && canEnter(id))}>
        {({ starts_at, provider_id, personName }, { pending, errors, save }) => {
          function submit(event: SubmitEvent<HTMLFormElement>) {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            save(async () => onEntered(await bookingsApi.enter(me.vendor.id, {
              service_id: service!.id, starts_at, provider_id,
              price: service!.price, currency: vendor!.currency,
              customer_name: text(form, "customer_name"), customer_phone: text(form, "customer_phone"),
            })));
          }
          return (
            <form onSubmit={submit}>
              <p>
                {service.name} with {personName}, {formatInZone(starts_at, vendor.timezone)}
                {" · "}{priceToPay(service.price, vendor.currency)}
              </p>
              <div className="row">
                <Field label="Name of the customer" name="customer_name" maxLength={150} autoComplete="off"
                  error={errors.customer_name} />
                <Field label="Phone (optional)" name="customer_phone" type="tel" maxLength={32} required={false}
                  autoComplete="off" hint="With the country code, e.g. +380501234567" error={errors.customer_phone} />
              </div>
              <p className="muted">They get no emails and cannot move or cancel it online, so please tell them the time and the price.</p>
              <div className="actions">
                <button disabled={pending}>{pending ? "Saving…" : "Add booking"}</button>
              </div>
            </form>
          );
        }}
      </TimePicker>
      {cancel}
    </div>
  );
}
