import { Link } from "react-router";
import { bookingsApi, type MyBooking } from "../bookingsApi";
import { formatPrice } from "../format";
import { formatInZone } from "../time";
import { ErrorMessage, useAction } from "../ui";
import { BookingList, StatusBadge } from "./BookingList";

/** What the current user has booked as a customer. */
export function MyBookingsPage() {
  return (
    <section className="card">
      <h1>My bookings</h1>
      <BookingList load={bookingsApi.mine}>
        {(booking, onChanged) => <Item key={booking.id} booking={booking} onChanged={onChanged} />}
      </BookingList>
    </section>
  );
}

function Item({ booking, onChanged }: { booking: MyBooking; onChanged: (booking: MyBooking) => void }) {
  const { pending, error, run } = useAction();
  const { vendor } = booking;
  const when = formatInZone(booking.starts_at, vendor.timezone);

  function cancel() {
    if (!window.confirm(`Cancel ${booking.service_name} on ${when}?`)) return;
    void run(async () => onChanged(await bookingsApi.cancel(booking.id)));
  }

  return (
    <li>
      <div className="item">
        <div className="grow">
          <strong>{when}</strong> <span className="muted">({vendor.timezone})</span>
          <p>{booking.service_name} with {booking.provider_name} · {formatPrice(booking.price, booking.currency)}</p>
          <p>
            {vendor.is_active ? <Link to={`/b/${vendor.id}`}>{vendor.name}</Link> : vendor.name}
            {vendor.phone_number && <> · <a href={`tel:${vendor.phone_number}`}>{vendor.phone_number}</a></>}
          </p>
          {vendor.address && <p className="muted">{vendor.address}</p>}
        </div>
        <StatusBadge booking={booking} />
      </div>
      {booking.status === "confirmed" && Date.parse(booking.starts_at) > Date.now() && (
        <div className="actions">
          <button className="secondary" disabled={pending} onClick={cancel}>
            {pending ? "Cancelling…" : "Cancel booking"}
          </button>
        </div>
      )}
      <ErrorMessage error={error} />
    </li>
  );
}
