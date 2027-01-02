import { useState } from "react";
import { addDays, formatTimeInZone, todayInZone } from "../time";
import { Field, LoadStatus, SelectField, useLoad } from "../ui";
import { vendorsApi, type PublicVendor } from "../vendorsApi";

const MAX_DAYS_AHEAD = 90; // as in services/free_times.py

/** The customer picks a person, or anyone, and a day, and sees when the service can start. */
export function FreeTimes({ vendor, serviceId, providers }: {
  vendor: PublicVendor;
  serviceId: string;
  providers: PublicVendor["staff"];
}) {
  const today = todayInZone(vendor.timezone);
  const lastDay = addDays(today, MAX_DAYS_AHEAD);
  const [personId, setPersonId] = useState(""); // "": anyone
  const [date, setDate] = useState(today);
  const inRange = date >= today && date <= lastDay; // also false for "", a date not fully typed

  return (
    <div className="free-times">
      <div className="row">
        <SelectField label="Person" value={personId} onChange={(event) => setPersonId(event.target.value)}
          options={[["", "Anyone"], ...providers.map((p): [string, string] => [p.id, p.full_name])]} />
        <Field label="Day" type="date" min={today} max={lastDay} value={date}
          onChange={(event) => setDate(event.target.value)}
          error={date && !inRange ? `Choose a day within the next ${MAX_DAYS_AHEAD} days.` : undefined} />
      </div>
      {inRange && (
        <Times key={date} vendorId={vendor.id} serviceId={serviceId} date={date}
          personId={personId} timezone={vendor.timezone} />
      )}
      <p className="muted">Times are in the time zone of the business: {vendor.timezone}.</p>
    </div>
  );
}

function Times({ vendorId, serviceId, date, personId, timezone }: {
  vendorId: string;
  serviceId: string;
  date: string;
  personId: string;
  timezone: string;
}) {
  const { data, error, reload } = useLoad(() => vendorsApi.freeTimes(vendorId, serviceId, date));
  if (!data) return <LoadStatus error={error} reload={reload} />;
  const times = data.filter((time) => !personId || time.provider_ids.includes(personId));
  if (times.length === 0) return <p role="status">No free times on this day. Please try another one.</p>;
  return (
    <ul className="times" aria-label="Free times">
      {times.map(({ starts_at }) => (
        <li key={starts_at}><time dateTime={starts_at}>{formatTimeInZone(starts_at, timezone)}</time></li>
      ))}
    </ul>
  );
}
