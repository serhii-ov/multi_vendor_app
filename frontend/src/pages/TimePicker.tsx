import { useState, type ReactNode } from "react";
import { ApiError } from "../api";
import { bookingsApi } from "../bookingsApi";
import { addDays, formatTimeInZone, todayInZone } from "../time";
import { ErrorMessage, Field, LoadStatus, SelectField, useAction, useLoad } from "../ui";
import type { PublicVendor } from "../vendorsApi";

const MAX_DAYS_AHEAD = 90; // as in bookings/free_times.py

export interface Choice {
  starts_at: string;
  provider_id: string | null; // null: anyone who is free
  personName: string;
}

/** What the last step gets, to save the booking. */
interface Saving {
  pending: boolean;
  errors: Record<string, string>; // by field name
  save: (action: () => Promise<void>) => void;
}

interface Props {
  vendor: PublicVendor;
  service: PublicVendor["services"][number];
  /** Whom to choose from. */
  providers: PublicVendor["staff"];
  /** Offer "Anyone" too. */
  anyone: boolean;
  /** The last step, shown once a time is chosen. */
  children: (choice: Choice, saving: Saving) => ReactNode;
}

/** Choosing a person, a day and one of the free times of a service. */
export function TimePicker({ vendor, service, providers, anyone, children }: Props) {
  const today = todayInZone(vendor.timezone);
  const lastDay = addDays(today, MAX_DAYS_AHEAD);
  const [personId, setPersonId] = useState(anyone ? "" : providers[0]?.id ?? ""); // "": anyone
  const [date, setDate] = useState(today);
  const inRange = date >= today && date <= lastDay; // also false for "", a date not fully typed
  const people = providers.map((p): [string, string] => [p.id, p.full_name]);

  return (
    <div className="free-times">
      <div className="row">
        <SelectField label="Person" value={personId} onChange={(event) => setPersonId(event.target.value)}
          options={anyone ? [["", "Anyone"], ...people] : people} />
        <Field label="Day" type="date" min={today} max={lastDay} value={date}
          onChange={(event) => setDate(event.target.value)}
          error={date && !inRange ? `Choose a day within the next ${MAX_DAYS_AHEAD} days.` : undefined} />
      </div>
      {inRange && (
        <Times key={`${date} ${personId}`} vendor={vendor} service={service} providers={providers}
          date={date} personId={personId} onDate={setDate}>
          {children}
        </Times>
      )}
      <p className="muted">Times are in the time zone of the business: {vendor.timezone}.</p>
    </div>
  );
}

function Times({ vendor, service, providers, date, personId, onDate, children }: Omit<Props, "anyone"> & {
  date: string;
  personId: string;
  onDate: (date: string) => void;
}) {
  const { data, error: loadError, reload } = useLoad(() => bookingsApi.freeTimes(vendor.id, service.id, date));
  const [chosen, setChosen] = useState("");
  const [isLast, setIsLast] = useState(false); // no later day has a free time
  const { pending, error, run, clearError } = useAction();
  if (!data) return <LoadStatus error={loadError} reload={reload} />;
  const times = data.filter((time) => !personId || time.provider_ids.includes(personId));

  function choose(starts_at: string) {
    clearError();
    setChosen(starts_at);
  }

  const findNextDay = () => void run(async () => {
    const next = await bookingsApi.nextFreeDay(vendor.id, service.id, date, personId);
    if (next.date) onDate(next.date);
    else setIsLast(true);
  });

  const save = (action: () => Promise<void>) => void run(async () => {
    try {
      await action();
    } catch (caught) {
      // Somebody may have been faster. But a wrong field can be corrected.
      if (!(caught instanceof ApiError) || Object.keys(caught.fields).length === 0) {
        setChosen("");
        reload();
      }
      throw caught;
    }
  });

  return (
    <>
      <ErrorMessage error={error} />
      {times.length === 0 && <p role="status">No free times on this day.</p>}
      <div className="times" role="group" aria-label="Free times">
        {times.map(({ starts_at }) => (
          <button key={starts_at} type="button" className={starts_at === chosen ? undefined : "secondary"}
            aria-pressed={starts_at === chosen} disabled={pending} onClick={() => choose(starts_at)}>
            {formatTimeInZone(starts_at, vendor.timezone)}
          </button>
        ))}
      </div>
      {chosen && (
        <div className="message free-times">
          {children({
            starts_at: chosen,
            provider_id: personId || null,
            personName: providers.find(({ id }) => id === personId)?.full_name ?? "anyone who is free",
          }, { pending, errors: error?.fields ?? {}, save })}
        </div>
      )}
      {isLast
        ? <p role="status">There are no free times on later days, up to {MAX_DAYS_AHEAD} days from today.</p>
        : (
          <div className="actions">
            <button type="button" className="secondary" disabled={pending} onClick={findNextDay}>Next free day</button>
          </div>
        )}
    </>
  );
}
