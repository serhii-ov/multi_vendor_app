import { useState, type ReactNode } from "react";
import { Link } from "react-router";
import { bookingsApi, type MyBooking, type When } from "../bookingsApi";
import { formatPrice } from "../format";
import { reviewsApi, type MyReview as Review } from "../reviewsApi";
import { formatInZone } from "../time";
import { ErrorMessage, LoadStatus, useAction, useLoad } from "../ui";
import { BookingList, StatusBadge, ViewButtons } from "./BookingList";
import { MoveBooking } from "./MoveBooking";
import { MyReview } from "./MyReview";

/** What the current user has booked as a customer. */
export function MyBookingsPage() {
  const { data, error, setData, reload } = useLoad(reviewsApi.mine);
  const [when, setWhen] = useState<When>("upcoming");
  const onReviewed = (bookingId: string, review: Review | null) => setData((all) => all && {
    ...all, reviews: [...all.reviews.filter((r) => r.booking_id !== bookingId), ...(review ? [review] : [])],
  });
  return (
    <section className="card">
      <h1>My bookings</h1>
      {error && <LoadStatus error={error} reload={reload} />}
      <ViewButtons views={["upcoming", "past"]} view={when} onChange={setWhen} />
      <BookingList key={when} when={when} load={(page) => bookingsApi.mine(when, page)}>
        {(booking, onChanged) => (
          <Item key={booking.id} booking={booking} onChanged={onChanged}>
            {data && (
              <MyReview bookingId={booking.id} label={`${booking.service_name} at ${booking.vendor.name}`}
                review={data.reviews.find((r) => r.booking_id === booking.id)} isOpen={data.open.includes(booking.id)}
                onChanged={(review) => onReviewed(booking.id, review)} />
            )}
          </Item>
        )}
      </BookingList>
    </section>
  );
}

function Item({ booking, onChanged, children }: {
  booking: MyBooking;
  onChanged: (booking: MyBooking) => void;
  children: ReactNode;
}) {
  const { pending, error, run } = useAction();
  const [moving, setMoving] = useState(false);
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
        moving ? (
          <MoveBooking booking={booking} vendorId={vendor.id} times={bookingsApi.moveTimes(booking.id)}
            notice="We email you and the business."
            move={(input) => bookingsApi.move(booking.id, input)} onClose={() => setMoving(false)}
            onMoved={(moved) => {
              setMoving(false);
              onChanged(moved);
            }} />
        ) : <div className="actions">
          <button className="secondary" disabled={pending} onClick={() => setMoving(true)}>Move</button>
          <button className="secondary" disabled={pending} onClick={cancel}>
            {pending ? "Cancelling…" : "Cancel booking"}
          </button>
        </div>
      )}
      <ErrorMessage error={error} />
      {children}
    </li>
  );
}
