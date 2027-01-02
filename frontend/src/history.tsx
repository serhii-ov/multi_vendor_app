/** Shows audit events: the history of a business and the activity of an account. */
import { useState } from "react";
import type { AuditEvent, Page } from "./api";
import { ErrorMessage, LoadStatus, useAction, useLoad } from "./ui";

const FIELD_NAMES: Record<string, string> = {
  name: "name", description: "description", category: "category", email: "contact email",
  phone_number: "contact phone", address: "address", timezone: "time zone", currency: "currency",
  duration_minutes: "duration in minutes", break_minutes: "break in minutes", price: "price", providers: "who provides it",
};

const formatMoment = (value: unknown) =>
  new Date(String(value)).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });

const quoted = (value: unknown) => (value ? `“${String(value)}”` : "nothing");

function describeChanges(changes: Record<string, [string, string] | null>): string {
  return Object.entries(changes).map(([field, values]) => {
    const name = FIELD_NAMES[field] ?? field;
    return values ? `${name} from ${quoted(values[0])} to ${quoted(values[1])}` : name;
  }).join(", ");
}

/** What happened, as the end of a sentence that starts with the person's name. */
function describe({ action, target_name, details }: AuditEvent): string {
  const person = target_name ?? "a former user";
  const customer = details.guest ? "a customer without an account" : person;
  const email = String(details.email ?? "someone whose address was removed");
  switch (action) {
    case "vendor.created": return "created the business";
    case "vendor.updated":
      return `changed ${describeChanges(details.changes as Record<string, [string, string] | null>)}`;
    case "vendor.closed": return "closed the business";
    case "vendor.reopened": return "reopened the business";
    case "vendor.exported": return "downloaded the data of the business";
    case "company.submitted": return "sent the company details for verification";
    case "company.approved": return "verified the company";
    case "company.rejected": return `could not verify the company: ${String(details.note)}`;
    case "invitation.sent": return `invited ${email}`;
    case "invitation.cancelled": return `cancelled the invitation of ${email}`;
    case "invitation.accepted": return "accepted the invitation and joined";
    case "invitation.declined": return `The invitation of ${email} was declined`;
    case "member.title_changed":
      return `changed the job title of ${person} from ${quoted(details.old)} to ${quoted(details.new)}`;
    case "member.role_changed":
      return `changed the role of ${person} from ${String(details.old)} to ${String(details.new)}`;
    case "member.suspended": return `suspended ${person}`;
    case "member.restored": return `restored the access of ${person}`;
    case "member.removed": return `removed ${person}`;
    case "member.left": return "left the business";
    case "ownership.transferred": return `transferred the ownership to ${person}`;
    case "service.created": return `added the service ${quoted(details.name)}`;
    case "service.updated":
      return `edited the service ${quoted(details.name)}: ${
        describeChanges(details.changes as Record<string, [string, string] | null>)}`;
    case "service.hidden": return `hid the service ${quoted(details.name)}`;
    case "service.shown": return `made the service ${quoted(details.name)} visible again`;
    case "booking.cancelled":
      return `cancelled the booking of ${customer} (${String(details.name)}, ${formatMoment(details.starts_at)})`;
    case "booking.moved":
      return `moved the booking of ${customer} (${String(details.name)}, ${formatMoment(details.old_starts_at)}) to ${
        details.starts_at === details.old_starts_at ? "another person" : formatMoment(details.starts_at)}`;
    case "review.answered": return "answered a review";
    case "review.reported": return `reported a review: ${String(details.note)}`;
    case "review.removed": return "removed a review that broke the rules";
    case "review.answer_removed": return `removed an answer to a review: ${String(details.note)}`;
    case "account.login": return details.site === "admin" ? "Logged in to the admin site" : "Logged in";
    case "account.logout_all": return "Logged out on all devices";
    case "account.password_changed": return "Password changed";
    case "account.password_reset": return "Password reset with an emailed link";
    case "account.two_factor_enabled": return "Two-factor login turned on";
    case "account.two_factor_disabled": return "Two-factor login turned off";
    case "account.recovery_codes_changed": return "New recovery codes created";
    case "account.email_changed": return "Email address changed";
    case "account.phone_changed": return "Phone number changed";
    case "account.exported": return "Personal data downloaded";
    default: return action; // added in the backend, but not here yet
  }
}

export function EventList({ load, showActor }: {
  load: (page: number) => Promise<Page<AuditEvent>>;
  showActor: boolean;
}) {
  const { data, error: loadError, setData, reload } = useLoad(() => load(1));
  const [page, setPage] = useState(1);
  const { pending, error, run } = useAction();
  if (!data) return <LoadStatus error={loadError} reload={reload} />;

  const more = () => void run(async () => {
    const next = await load(page + 1);
    setPage(page + 1);
    // New events move older ones to the next page, so some may come twice.
    setData((all) => all && {
      ...next,
      results: [...all.results, ...next.results.filter(({ id }) => !all.results.some((e) => e.id === id))],
    });
  });

  return (
    <>
      {data.results.length === 0 && <p>Nothing has been recorded yet.</p>}
      <ul className="list">
        {data.results.map((event) => (
          <li key={event.id}>
            <div className="item">
              <span className="grow">
                {showActor && event.action !== "invitation.declined" && (
                  <strong>{event.actor_name ?? "Booking Marketplace"} </strong>
                )}
                {describe(event)}
              </span>
              <span className="muted">
                {formatMoment(event.created_at)}
              </span>
            </div>
          </li>
        ))}
      </ul>
      <ErrorMessage error={error} />
      {data.next && (
        <div className="actions">
          <button className="secondary" disabled={pending} onClick={more}>{pending ? "Loading…" : "Show older"}</button>
        </div>
      )}
    </>
  );
}
