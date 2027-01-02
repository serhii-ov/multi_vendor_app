/** Typed calls of the bookings/ app. Types match bookings/serializers.py. */
import { send, sendAuthed, type Page } from "./api";
import type { Vendor } from "./vendorsApi";

export type BookingStatus = "confirmed" | "completed" | "cancelled" | "no_show";
export type When = "upcoming" | "past"; // past ones include cancelled ones

/** A moment when a service can start, and who is free then. */
export interface FreeTime {
  starts_at: string; // ISO 8601 in UTC
  provider_ids: string[];
}

interface Booking {
  id: string;
  service_name: string; // this and the price are as they were when it was booked
  starts_at: string;
  ends_at: string;
  price: string;
  currency: string;
  status: BookingStatus;
  cancelled_by: "" | "customer" | "business";
  provider_name: string;
}

export interface MyBooking extends Booking {
  vendor: Pick<Vendor, "id" | "name" | "email" | "phone_number" | "address" | "timezone"> & { is_active: boolean };
}

export interface VendorBooking extends Booking {
  customer_name: string;
  has_account: boolean; // false: entered by the business, so no emails reach the customer
  customer_phone: string | null; // hidden once the time is over
  outside_work_time: boolean; // the person now has time off or other hours
  no_longer_provides: boolean; // the person was taken off the service
}

export interface BookingInput {
  service_id: string;
  starts_at: string;
  provider_id: string | null; // null: anyone who is free
  price: string; // what the customer sees: refused if it has changed
}

/** A booking the business enters for a customer who called. */
export interface EnteredBookingInput extends Omit<BookingInput, "price"> {
  customer_name: string;
  customer_phone: string;
}

const vendorPath = (vendorId: string) => `/vendors/${encodeURIComponent(vendorId)}/bookings/`;

const publicPath = (vendorId: string, serviceId: string) =>
  `/public/vendors/${encodeURIComponent(vendorId)}/services/${serviceId}/`;

export const bookingsApi = {
  /** The first day after `after` with a free time, or null. Works without logging in. */
  nextFreeDay: (vendorId: string, serviceId: string, after: string, providerId: string) =>
    send<{ date: string | null }>(`${publicPath(vendorId, serviceId)}next-free-day/?after=${after}${
      providerId && `&provider_id=${providerId}`}`),
  /** `date` is a day in the time zone of the business: "2027-01-31". Works without logging in. */
  freeTimes: (vendorId: string, serviceId: string, date: string) =>
    send<FreeTime[]>(`${publicPath(vendorId, serviceId)}free-times/?date=${date}`),

  create: (input: BookingInput) => sendAuthed<MyBooking>("/bookings/", { method: "POST", json: input }),
  mine: (when: When, page: number) => sendAuthed<Page<MyBooking>>(`/bookings/?when=${when}&page=${page}`),
  cancel: (id: string) => sendAuthed<MyBooking>(`/bookings/${id}/cancel/`, { method: "POST" }),

  /** Staff get only the bookings with them. */
  ofVendor: (vendorId: string, when: When, page: number) =>
    sendAuthed<Page<VendorBooking>>(`${vendorPath(vendorId)}?when=${when}&page=${page}`),
  enter: (vendorId: string, input: EnteredBookingInput) =>
    sendAuthed<VendorBooking>(vendorPath(vendorId), { method: "POST", json: input }),
  setStatus: (vendorId: string, id: string, status: Exclude<BookingStatus, "confirmed">) =>
    sendAuthed<VendorBooking>(`${vendorPath(vendorId)}${id}/status/`, { method: "PUT", json: { status } }),
};
