import type { ReactNode } from "react";
import { bookingsApi, type VendorBooking } from "../bookingsApi";
import { addDays, todayInZone } from "../time";
import { Field, LoadStatus, SelectField, useLoad } from "../ui";
import { vendorsApi, type Membership } from "../vendorsApi";

interface Props {
  me: Membership;
  date: string; // in the time zone of the business: "2027-01-31"
  personId: string; // "": everyone
  onChange: (date: string, personId: string) => void;
  children: (booking: VendorBooking, onChanged: (booking: VendorBooking) => void) => ReactNode;
}

/** All bookings of one day, for everyone or one person. Staff see only those with them. */
export function DayView({ me, date, personId, onChange, children }: Props) {
  const today = todayInZone(me.vendor.timezone);
  const isDate = /^20\d\d-\d\d-\d\d$/.test(date) && !Number.isNaN(Date.parse(date)); // false while it is being typed
  const weekday = isDate && new Date(date).toLocaleDateString("en-GB", { weekday: "long", timeZone: "UTC" });
  return (
    <>
      <div className="row">
        <Field label="Day" type="date" value={date} hint={weekday || undefined}
          onChange={(event) => onChange(event.target.value, personId)} />
        {me.role !== "staff" && (
          <PersonField vendorId={me.vendor.id} value={personId} onChange={(id) => onChange(date, id)} />
        )}
      </div>
      <div className="actions">
        <button className="secondary" disabled={!isDate} onClick={() => onChange(addDays(date, -1), personId)}>Day before</button>
        <button className="secondary" disabled={date === today} onClick={() => onChange(today, personId)}>Today</button>
        <button className="secondary" disabled={!isDate} onClick={() => onChange(addDays(date, 1), personId)}>Day after</button>
      </div>
      {isDate && <Day key={`${date} ${personId}`} vendorId={me.vendor.id} date={date} personId={personId}>{children}</Day>}
    </>
  );
}

function PersonField({ vendorId, value, onChange }: {
  vendorId: string;
  value: string;
  onChange: (id: string) => void;
}) {
  const { data } = useLoad(() => vendorsApi.members(vendorId));
  const people = (data ?? []).map((m): [string, string] => [m.id, m.full_name]);
  return (
    <SelectField label="Person" value={data ? value : ""} onChange={(event) => onChange(event.target.value)}
      options={[["", "Everyone"], ...people]} />
  );
}

function Day({ vendorId, date, personId, children }: {
  vendorId: string;
  date: string;
  personId: string;
  children: Props["children"];
}) {
  const { data, error, setData, reload } = useLoad(() => bookingsApi.dayOfVendor(vendorId, date, personId));
  if (!data) return <LoadStatus error={error} reload={reload} />;
  const replace = (changed: VendorBooking) => setData((all) => all && all
    .map((booking) => (booking.id === changed.id ? changed : booking))
    .sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at)));
  return (
    <>
      <p role="status">{data.length === 0 ? "No bookings on this day." : data.length === 1 ? "1 booking" : `${data.length} bookings`}</p>
      <ul className="list">{data.map((booking) => children(booking, replace))}</ul>
    </>
  );
}
