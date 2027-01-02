import { useState } from "react";
import { Link, useLocation } from "react-router";
import { useAuth } from "../auth";
import { bookingsApi, type MyBooking } from "../bookingsApi";
import { priceToPay } from "../format";
import { formatInZone } from "../time";
import type { PublicVendor } from "../vendorsApi";
import { TimePicker } from "./TimePicker";

const NOTICE_HOURS = 2; // as CUSTOMER_NOTICE in bookings/free_times.py

/** The customer picks a free time of a service and books it. */
export function FreeTimes({ vendor, service, providers }: {
  vendor: PublicVendor;
  service: PublicVendor["services"][number];
  providers: PublicVendor["staff"];
}) {
  const { user } = useAuth();
  const { pathname } = useLocation();
  const back = { from: `${pathname}?service=${service.id}` };
  const [booked, setBooked] = useState<MyBooking | null>(null);

  if (booked) {
    return (
      <div className="message" role="status">
        <p>
          <strong>Booked:</strong> {booked.service_name} with {booked.provider_name}
          , {formatInZone(booked.starts_at, vendor.timezone)} ({vendor.timezone}).
        </p>
        <p>We are emailing you the details. You can move or cancel it under <Link to="/bookings">My bookings</Link>.</p>
      </div>
    );
  }
  return (
    <>
      <p className="muted">
        You can book online until {NOTICE_HOURS} hours before.
        {vendor.phone_number && " To come sooner, please call."}
      </p>
      <TimePicker vendor={vendor} times={bookingsApi.times(vendor.id, service.id)} providers={providers} anyone>
        {({ starts_at, provider_id, personName }, { pending, save }) => (
          <>
            <p>
              {service.name} with {personName}, {formatInZone(starts_at, vendor.timezone)}
              {" · "}{priceToPay(service.price, vendor.currency)}.
            </p>
            {user ? (
              <>
                <p className="muted">{vendor.name} will see your name and phone number.</p>
                <div className="actions">
                  <button disabled={pending}
                    onClick={() => save(async () => setBooked(await bookingsApi.create({
                      service_id: service.id, starts_at, provider_id,
                      price: service.price, currency: vendor.currency,
                    })))}>
                    {pending ? "Booking…" : "Book"}
                  </button>
                </div>
              </>
            ) : (
              <p>
                <Link to="/login" state={back}>Log in</Link> or{" "}
                <Link to="/register" state={back}>sign up</Link> to book. You will come back to
                this page.
              </p>
            )}
          </>
        )}
      </TimePicker>
    </>
  );
}
