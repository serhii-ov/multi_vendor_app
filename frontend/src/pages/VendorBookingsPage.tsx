import { useState } from "react";
import { Link, useParams } from "react-router";
import { bookingsApi, type VendorBooking } from "../bookingsApi";
import { formatPrice } from "../format";
import { formatInZone, formatTimeInZone } from "../time";
import { ErrorMessage, LoadStatus, useAction, useLoad } from "../ui";
import { vendorsApi, type Membership } from "../vendorsApi";
import { BookingList, StatusBadge } from "./BookingList";
import { EnterBooking } from "./EnterBooking";
import { MoveBooking } from "./MoveBooking";

/** Bookings of a business. Staff see only those with them. */
export function VendorBookingsPage() {
  const { vendorId = "" } = useParams();
  return <VendorBookings key={vendorId} vendorId={vendorId} />;
}

function VendorBookings({ vendorId }: { vendorId: string }) {
  const { data: me, error, reload } = useLoad(() => vendorsApi.detail(vendorId));
  const [adding, setAdding] = useState(false);
  const [added, setAdded] = useState<VendorBooking | null>(null);
  if (!me) return <section className="card"><LoadStatus error={error} reload={reload} /></section>;
  return (
    <>
      <p><Link to={`/businesses/${vendorId}`}>← {me.vendor.name}</Link></p>
      <section className="card">
        <h1>{me.role === "staff" ? "Bookings with me" : "Bookings"}</h1>
        <p className="muted">All times are in the time zone of the business: {me.vendor.timezone}.</p>
        {adding ? (
          <EnterBooking me={me} onCancel={() => setAdding(false)}
            onEntered={(booking) => {
              setAdded(booking);
              setAdding(false);
            }} />
        ) : (
          <div className="actions">
            <button onClick={() => { setAdded(null); setAdding(true); }}>Add a booking</button>
          </div>
        )}
        {added && (
          <p className="message" role="status">
            Added: {added.customer_name}, {formatInZone(added.starts_at, me.vendor.timezone)} with {added.provider_name}.
          </p>
        )}
        <BookingList key={added?.id} load={(when, page) => bookingsApi.ofVendor(vendorId, when, page)}>
          {(booking, onChanged) => <Item key={booking.id} me={me} booking={booking} onChanged={onChanged} />}
        </BookingList>
      </section>
    </>
  );
}

function Item({ me, booking, onChanged }: {
  me: Membership;
  booking: VendorBooking;
  onChanged: (booking: VendorBooking) => void;
}) {
  const { pending, error, run } = useAction();
  const [moving, setMoving] = useState(false);
  const { id: vendorId, timezone } = me.vendor;
  const when = formatInZone(booking.starts_at, timezone);
  const begun = Date.parse(booking.starts_at) <= Date.now();

  function change(status: "cancelled" | "completed" | "no_show", question: string) {
    if (!window.confirm(`${question} This cannot be undone.`)) return;
    void run(async () => onChanged(await bookingsApi.setStatus(vendorId, booking.id, status)));
  }

  return (
    <li>
      <div className="item">
        <div className="grow">
          <strong>{when}–{formatTimeInZone(booking.ends_at, timezone)}</strong>
          <p>{booking.service_name} with {booking.provider_name} · {formatPrice(booking.price, booking.currency)}</p>
          <p>
            {booking.customer_name}
            {!booking.has_account && " (added by the business)"}
            {booking.customer_phone && <> · <a href={`tel:${booking.customer_phone}`}>{booking.customer_phone}</a></>}
          </p>
        </div>
        <StatusBadge booking={booking} />
      </div>
      {booking.outside_work_time && (
        <p className="message error">
          {booking.provider_name} has time off or other working hours then. Move the booking, call the customer or cancel it.
        </p>
      )}
      {booking.no_longer_provides && (
        <p className="message error">
          {booking.provider_name} no longer provides this service. If they cannot do it this time, move
          the booking, call the customer or cancel it.
        </p>
      )}
      {booking.status === "confirmed" && moving && (
        <MoveBooking booking={booking} vendorId={vendorId} times={bookingsApi.moveTimesOfVendor(vendorId, booking.id)}
          onlyMemberId={me.role === "staff" ? me.member_id : undefined}
          notice={booking.has_account
            ? "We email the customer. Please ask them first whether the time suits them."
            : "Please call the customer: they get no email."}
          move={(input) => bookingsApi.moveOfVendor(vendorId, booking.id, input)} onClose={() => setMoving(false)}
          onMoved={(moved) => {
            setMoving(false);
            onChanged(moved);
          }} />
      )}
      {booking.status === "confirmed" && !moving && (
        <div className="actions">
          {!begun && (
            <button className="secondary" disabled={pending} onClick={() => setMoving(true)}>Move</button>
          )}
          {begun && (
            <>
              <button className="secondary" disabled={pending}
                onClick={() => change("completed", `Did ${booking.customer_name} come on ${when}?`)}>
                Completed
              </button>
              <button className="secondary" disabled={pending}
                onClick={() => change("no_show", `Mark that ${booking.customer_name} did not come on ${when}?`)}>
                Did not come
              </button>
            </>
          )}
          <button className="secondary" disabled={pending}
            onClick={() => change("cancelled", `Cancel the booking of ${booking.customer_name} on ${when}? ${
              booking.has_account ? "We email them." : "Please call them: they get no email."}`)}>
            Cancel booking
          </button>
        </div>
      )}
      <ErrorMessage error={error} />
    </li>
  );
}
