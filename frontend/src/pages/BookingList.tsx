/** What the bookings of a customer and those of a business have in common. */
import { useState, type ReactNode } from "react";
import type { Page } from "../api";
import type { BookingStatus, When } from "../bookingsApi";
import { ErrorMessage, LoadStatus, useAction, useLoad } from "../ui";

const STATUS_NAMES: Record<BookingStatus, string> = {
  confirmed: "Confirmed", completed: "Completed", cancelled: "Cancelled", no_show: "No-show",
};

export function StatusBadge({ booking }: {
  booking: { status: BookingStatus; cancelled_by: "" | "customer" | "business" };
}) {
  return (
    <span className={booking.status === "confirmed" ? "badge ok" : "badge"}>
      {STATUS_NAMES[booking.status]}{booking.cancelled_by && ` by the ${booking.cancelled_by}`}
    </span>
  );
}

interface Listed {
  id: string;
  starts_at: string;
}

/** Upcoming bookings, or past and cancelled ones, page by page. */
export function BookingList<T extends Listed>({ load, children }: {
  load: (when: When, page: number) => Promise<Page<T>>;
  children: (booking: T, onChanged: (booking: T) => void) => ReactNode;
}) {
  const [when, setWhen] = useState<When>("upcoming");
  return (
    <>
      <div className="actions">
        {(["upcoming", "past"] as const).map((value) => (
          <button key={value} className={value === when ? undefined : "secondary"} aria-pressed={value === when}
            onClick={() => setWhen(value)}>
            {value === "upcoming" ? "Upcoming" : "Past and cancelled"}
          </button>
        ))}
      </div>
      <Pages key={when} when={when} load={(page) => load(when, page)}>{children}</Pages>
    </>
  );
}

function Pages<T extends Listed>({ when, load, children }: {
  when: When;
  load: (page: number) => Promise<Page<T>>;
  children: (booking: T, onChanged: (booking: T) => void) => ReactNode;
}) {
  const { data, error: loadError, setData, reload } = useLoad(() => load(1));
  const [page, setPage] = useState(1);
  const { pending, error, run } = useAction();
  if (!data) return <LoadStatus error={loadError} reload={reload} />;

  const more = () => void run(async () => {
    const next = await load(page + 1);
    setPage(page + 1);
    // New bookings move others to the next page, so some may come twice.
    setData((all) => all && {
      ...next,
      results: [...all.results, ...next.results.filter(({ id }) => !all.results.some((b) => b.id === id))],
    });
  });
  const replace = (changed: T) => setData((all) => all && {
    ...all,
    // In the order of the server: the time may have changed
    results: all.results.map((booking) => (booking.id === changed.id ? changed : booking))
      .sort((a, b) => (Date.parse(a.starts_at) - Date.parse(b.starts_at)) * (when === "upcoming" ? 1 : -1)),
  });

  return (
    <>
      {data.results.length === 0 && <p>{when === "upcoming" ? "No upcoming bookings." : "Nothing here yet."}</p>}
      <ul className="list">{data.results.map((booking) => children(booking, replace))}</ul>
      <ErrorMessage error={error} />
      {data.next && (
        <div className="actions">
          <button className="secondary" disabled={pending} onClick={more}>{pending ? "Loading…" : "Show more"}</button>
        </div>
      )}
    </>
  );
}
