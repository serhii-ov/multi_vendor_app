import { useState } from "react";
import { Link, useLocation } from "react-router";
import { useAuth } from "../auth";
import { bookingsApi, type MyBooking } from "../bookingsApi";
import { formatPrice } from "../format";
import { addDays, formatInZone, formatTimeInZone, todayInZone } from "../time";
import { ErrorMessage, Field, LoadStatus, SelectField, useAction, useLoad } from "../ui";
import type { PublicVendor } from "../vendorsApi";

const MAX_DAYS_AHEAD = 90; // as in bookings/free_times.py

interface Props {
  vendor: PublicVendor;
  service: PublicVendor["services"][number];
  providers: PublicVendor["staff"];
}

/** The customer picks a person, or anyone, and a day, then books one of the free times. */
export function FreeTimes({ vendor, service, providers }: Props) {
  const today = todayInZone(vendor.timezone);
  const lastDay = addDays(today, MAX_DAYS_AHEAD);
  const [personId, setPersonId] = useState(""); // "": anyone
  const [date, setDate] = useState(today);
  const [booked, setBooked] = useState<MyBooking | null>(null);
  const inRange = date >= today && date <= lastDay; // also false for "", a date not fully typed

  if (booked) {
    return (
      <div className="message" role="status">
        <p>
          <strong>Booked:</strong> {booked.service_name} with {booked.provider_name}
          , {formatInZone(booked.starts_at, vendor.timezone)} ({vendor.timezone}).
        </p>
        <p>We have emailed you the details. You can cancel under <Link to="/bookings">My bookings</Link>.</p>
      </div>
    );
  }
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
        <Times key={`${date} ${personId}`} vendor={vendor} service={service} providers={providers}
          date={date} personId={personId} onBooked={setBooked} onDate={setDate} />
      )}
      <p className="muted">Times are in the time zone of the business: {vendor.timezone}.</p>
    </div>
  );
}

function Times({ vendor, service, providers, date, personId, onBooked, onDate }: Props & {
  date: string;
  personId: string;
  onBooked: (booking: MyBooking) => void;
  onDate: (date: string) => void;
}) {
  const { user } = useAuth();
  const location = useLocation();
  const { data, error: loadError, reload } = useLoad(() => bookingsApi.freeTimes(vendor.id, service.id, date));
  const [chosen, setChosen] = useState("");
  const [isLast, setIsLast] = useState(false); // no later day has a free time
  const { pending, error, run, clearError } = useAction();
  if (!data) return <LoadStatus error={loadError} reload={reload} />;
  const times = data.filter((time) => !personId || time.provider_ids.includes(personId));
  const person = providers.find(({ id }) => id === personId)?.full_name ?? "anyone who is free";

  function choose(starts_at: string) {
    clearError();
    setChosen(starts_at);
  }

  const findNextDay = () => void run(async () => {
    const next = await bookingsApi.nextFreeDay(vendor.id, service.id, date, personId);
    if (next.date) onDate(next.date);
    else setIsLast(true);
  });

  async function book() {
    const done = await run(async () => onBooked(await bookingsApi.create({
      service_id: service.id, starts_at: chosen, provider_id: personId || null, price: service.price,
    })));
    if (!done) {
      setChosen("");
      reload(); // somebody may have been faster
    }
  }

  return (
    <>
      <ErrorMessage error={error} />
      {times.length === 0 && <p role="status">No free times on this day.</p>}
      <div className="times" role="group" aria-label="Free times">
        {times.map(({ starts_at }) => (
          <button key={starts_at} className={starts_at === chosen ? undefined : "secondary"}
            aria-pressed={starts_at === chosen} disabled={pending} onClick={() => choose(starts_at)}>
            {formatTimeInZone(starts_at, vendor.timezone)}
          </button>
        ))}
      </div>
      {chosen && (
        <div className="message free-times">
          <p>
            {service.name} with {person}, {formatInZone(chosen, vendor.timezone)}
            {" · "}{formatPrice(service.price, vendor.currency)}, paid at the business.
          </p>
          {user ? (
            <>
              <p className="muted">{vendor.name} will see your name and phone number.</p>
              <div className="actions">
                <button disabled={pending} onClick={() => void book()}>{pending ? "Booking…" : "Book"}</button>
              </div>
            </>
          ) : (
            <p><Link to="/login" state={{ from: location.pathname }}>Log in</Link> to book. You will come back to this page.</p>
          )}
        </div>
      )}
      {isLast
        ? <p role="status">There are no free times on later days, up to {MAX_DAYS_AHEAD} days from today.</p>
        : (
          <div className="actions">
            <button className="secondary" disabled={pending} onClick={findNextDay}>Next free day</button>
          </div>
        )}
    </>
  );
}
