import { useState, type SubmitEvent } from "react";
import { Link, useParams } from "react-router";
import { formatInZone, zonedToIso } from "../time";
import { ErrorMessage, Field, LoadStatus, text, useAction, useLoad } from "../ui";
import { vendorsApi, type Interval, type TimeOff } from "../vendorsApi";

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

/** Work time of one member. Members edit their own; the owner and admins can only look at others'. */
export function MemberPage() {
  const { vendorId = "", memberId = "" } = useParams();
  return <WorkTime key={`${vendorId}/${memberId}`} vendorId={vendorId} memberId={memberId} />;
}

interface Ids {
  vendorId: string;
  memberId: string;
}

function WorkTime({ vendorId, memberId }: Ids) {
  const { data, error, reload } = useLoad(async () => {
    const [me, members, hours, timeOff] = await Promise.all([
      vendorsApi.detail(vendorId),
      vendorsApi.members(vendorId),
      vendorsApi.workingHours(vendorId, memberId),
      vendorsApi.timeOff(vendorId, memberId),
    ]);
    return { me, member: members.find(({ id }) => id === memberId), hours, timeOff };
  });
  const back = <p><Link to={`/businesses/${vendorId}`}>← {data?.me.vendor.name ?? "Back to the business"}</Link></p>;
  if (!data) return <>{back}<section className="card"><LoadStatus error={error} reload={reload} /></section></>;

  const editable = data.me.member_id === memberId;
  const { timezone } = data.hours;
  return (
    <>
      {back}
      <h1>{editable ? "My work time" : `Work time of ${data.member?.full_name ?? "a team member"}`}</h1>
      <p className="muted">
        All times are in the time zone of the business: {timezone}.
        {!editable && " Only the team member can change them."}
      </p>
      <HoursSection vendorId={vendorId} memberId={memberId} initial={data.hours.intervals} editable={editable} />
      <TimeOffSection vendorId={vendorId} memberId={memberId} initial={data.timeOff}
        timezone={timezone} editable={editable} />
    </>
  );
}

/** Bookings stay when the work time changes, so somebody has to decide about them. */
function AffectedBookings({ count, vendorId }: { count: number; vendorId: string }) {
  return count > 0 && (
    <p className="message error" role="alert">
      {count === 1 ? "1 booking with you does" : `${count} bookings with you do`} not fit your work time. Nothing
      was cancelled and the customers do not know.{" "}
      <Link to={`/businesses/${vendorId}/bookings?view=upcoming`}>See your bookings</Link>
    </p>
  );
}

// --- Regular week ---------------------------------------------------------- //
/** An interval in the editor. The key lets React follow a row while others are added or removed. */
type Row = Interval & { key: number };

let lastKey = 0;
const toRow = (interval: Interval): Row => ({
  weekday: interval.weekday,
  start_time: interval.start_time.slice(0, 5), // "09:00:00" -> "09:00"
  end_time: interval.end_time.slice(0, 5),
  key: ++lastKey,
});

function HoursSection({ vendorId, memberId, initial, editable }: Ids & { initial: Interval[]; editable: boolean }) {
  const [rows, setRows] = useState(() => initial.map(toRow));
  const [saved, setSaved] = useState(false);
  const [affected, setAffected] = useState(0);
  const { pending, error, run, clearError } = useAction();

  function change(update: (rows: Row[]) => Row[]) {
    setSaved(false);
    clearError(); // its indexes would point at the wrong rows
    setRows(update);
  }

  function add(weekday: number) {
    change((all) => {
      const last = all.filter((row) => row.weekday === weekday).at(-1);
      return [...all, toRow({
        weekday, start_time: last?.end_time ?? "09:00", end_time: last ? "" : "18:00",
      })];
    });
  }

  const edit = (key: number, values: Partial<Interval>) =>
    change((all) => all.map((row) => (row.key === key ? { ...row, ...values } : row)));

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    void run(async () => {
      const { intervals, affected_bookings = 0 } = await vendorsApi.setWorkingHours(
        vendorId, memberId,
        rows.map(({ weekday, start_time, end_time }) => ({ weekday, start_time, end_time })),
      );
      setRows(intervals.map(toRow));
      setAffected(affected_bookings);
    }).then(setSaved);
  }

  if (!editable) {
    return (
      <section className="card">
        <h2>Regular week</h2>
        <ul className="list">
          {WEEKDAYS.map((name, weekday) => (
            <li key={name}>
              <div className="item">
                <strong className="grow">{name}</strong>
                <span>
                  {rows.filter((row) => row.weekday === weekday)
                    .map((row) => `${row.start_time}–${row.end_time}`).join(", ") || "Day off"}
                </span>
              </div>
            </li>
          ))}
        </ul>
      </section>
    );
  }

  // The list is sent in the order of `rows`, so the errors have the same indexes.
  const rowError = (row: Row) => {
    const path = `intervals.${rows.indexOf(row)}`;
    return error?.fields[`${path}.start_time`] ?? error?.fields[`${path}.end_time`];
  };
  const listError = error?.fields.intervals ?? error?.fields["intervals.non_field_errors"] ?? error?.message;

  return (
    <section className="card">
      <h2>Regular week</h2>
      <p className="muted">
        Add several intervals for a day with a break. For midnight, end at 00:00 and continue on the next day.
      </p>
      <form onSubmit={submit}>
        <fieldset className="plain" disabled={pending}>
          {WEEKDAYS.map((name, weekday) => {
            const day = rows.filter((row) => row.weekday === weekday);
            return (
              <fieldset className="day" key={name}>
                <legend>{name}</legend>
                {day.length === 0 && <span className="muted">Day off</span>}
                {day.map((row) => (
                  <div key={row.key}>
                    <div className="interval">
                      <input type="time" required aria-label={`${name}, start`} value={row.start_time}
                        onChange={(event) => edit(row.key, { start_time: event.target.value })} />
                      <span aria-hidden="true">–</span>
                      <input type="time" required aria-label={`${name}, end`} value={row.end_time}
                        aria-invalid={Boolean(rowError(row))}
                        onChange={(event) => edit(row.key, { end_time: event.target.value })} />
                      <button type="button" className="link" aria-label={`Remove ${name} ${row.start_time}–${row.end_time}`}
                        onClick={() => change((all) => all.filter(({ key }) => key !== row.key))}>
                        Remove
                      </button>
                    </div>
                    {rowError(row) && <small className="field-error">{rowError(row)}</small>}
                  </div>
                ))}
                <div className="actions">
                  <button type="button" className="secondary" aria-label={`Add hours on ${name}`}
                    onClick={() => add(weekday)}>
                    Add hours
                  </button>
                </div>
              </fieldset>
            );
          })}
        </fieldset>
        {error && <p className="message error" role="alert">{listError}</p>}
        <div className="actions"><button disabled={pending}>{pending ? "Saving…" : "Save week"}</button></div>
        {saved && <p className="message" role="status">Working hours saved.</p>}
        {saved && <AffectedBookings count={affected} vendorId={vendorId} />}
      </form>
    </section>
  );
}

// --- Time off --------------------------------------------------------------- //
function TimeOffSection({ vendorId, memberId, initial, timezone, editable }:
  Ids & { initial: TimeOff[]; timezone: string; editable: boolean }) {
  const [items, setItems] = useState(initial);
  const [affected, setAffected] = useState(0);
  const { pending, error, run } = useAction();
  const errors = error?.fields ?? {};

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    void run(async () => {
      const added = await vendorsApi.addTimeOff(vendorId, memberId, {
        starts_at: zonedToIso(text(form, "starts_at"), timezone),
        ends_at: zonedToIso(text(form, "ends_at"), timezone),
        reason: text(form, "reason"),
      });
      setItems((all) => [...all, added].sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at)));
      setAffected(added.affected_bookings ?? 0);
      element.reset();
    });
  }

  return (
    <section className="card">
      <h2>Time off</h2>
      {items.length === 0 && <p>No time off planned.</p>}
      <ul className="list">
        {items.map((item) => (
          <TimeOffItem key={item.id} item={item} timezone={timezone}
            onRemove={editable ? async () => {
              await vendorsApi.removeTimeOff(vendorId, memberId, item.id);
              setItems((all) => all.filter(({ id }) => id !== item.id));
              setAffected(0); // perhaps they fit again
            } : undefined} />
        ))}
      </ul>
      <AffectedBookings count={affected} vendorId={vendorId} />
      {editable && (
        <form onSubmit={submit}>
          <ErrorMessage error={error} />
          <div className="row">
            <Field label="From" name="starts_at" type="datetime-local" max="9998-12-31T23:59" error={errors.starts_at} />
            <Field label="Until" name="ends_at" type="datetime-local" max="9998-12-31T23:59" error={errors.ends_at} />
          </div>
          <Field label="Reason (optional)" name="reason" maxLength={200} required={false}
            hint="The owner and admins of the business can see it." error={errors.reason} />
          <div className="actions"><button disabled={pending}>{pending ? "Saving…" : "Add time off"}</button></div>
        </form>
      )}
    </section>
  );
}

function TimeOffItem({ item, timezone, onRemove }: {
  item: TimeOff;
  timezone: string;
  onRemove?: () => Promise<void>;
}) {
  const { pending, error, run } = useAction();
  return (
    <li>
      <div className="item">
        <div className="grow">
          <strong>{formatInZone(item.starts_at, timezone)} – {formatInZone(item.ends_at, timezone)}</strong>
          {item.reason && <p className="muted">{item.reason}</p>}
        </div>
        {onRemove && (
          <button className="secondary" disabled={pending} onClick={() => void run(onRemove)}>Remove</button>
        )}
      </div>
      <ErrorMessage error={error} />
    </li>
  );
}
