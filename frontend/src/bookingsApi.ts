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
  service_id: string | null;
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
  price: string; // these two: what the customer sees. Refused if it has changed
  currency: string;
}

/** A booking the business enters for a customer who called. */
export interface EnteredBookingInput extends BookingInput {
  customer_name: string;
  customer_phone: string;
}

export type MoveInput = Pick<BookingInput, "starts_at" | "provider_id">;

/** Where to ask for free times. */
export interface TimeSource {
  /** `date` is a day in the time zone of the business: "2027-01-31". */
  freeTimes: (date: string) => Promise<FreeTime[]>;
  /** The first day after `after` with a free time, or null. `providerId` "": anyone. */
  nextFreeDay: (after: string, providerId: string) => Promise<{ date: string | null }>;
}

const nextDayPath = (after: string, providerId: string) =>
  `next-free-day/?after=${after}${providerId && `&provider_id=${providerId}`}`;

/** Times to which a booking can be moved. `path` is that of its time. */
const moveTimes = (path: string): TimeSource => ({
  freeTimes: (date) => sendAuthed(`${path}?date=${date}`),
  nextFreeDay: (after, providerId) => sendAuthed(path + nextDayPath(after, providerId)),
});

/** For a new booking of a service. `path` is that of the service. */
const newTimes = (path: string, get: typeof send): TimeSource => ({
  freeTimes: (date) => get(`${path}free-times/?date=${date}`),
  nextFreeDay: (after, providerId) => get(path + nextDayPath(after, providerId)),
});

const vendorPath = (vendorId: string) => `/vendors/${encodeURIComponent(vendorId)}/bookings/`;

const publicPath = (vendorId: string, serviceId: string) =>
  `/public/vendors/${encodeURIComponent(vendorId)}/services/${serviceId}/`;

export const bookingsApi = {
  /** Of a service. Works without logging in. */
  times: (vendorId: string, serviceId: string) => newTimes(publicPath(vendorId, serviceId), send),
  /** For the team: also those that are too soon for customers. */
  timesForTeam: (vendorId: string, serviceId: string) =>
    newTimes(`/vendors/${encodeURIComponent(vendorId)}/services/${serviceId}/`, sendAuthed),

  create: (input: BookingInput) => sendAuthed<MyBooking>("/bookings/", { method: "POST", json: input }),
  mine: (when: When, page: number) => sendAuthed<Page<MyBooking>>(`/bookings/?when=${when}&page=${page}`),
  cancel: (id: string) => sendAuthed<MyBooking>(`/bookings/${id}/cancel/`, { method: "POST" }),

  moveTimes: (id: string) => moveTimes(`/bookings/${id}/time/`),
  move: (id: string, input: MoveInput) =>
    sendAuthed<MyBooking>(`/bookings/${id}/time/`, { method: "PUT", json: input }),

  /** Staff get only the bookings with them. */
  ofVendor: (vendorId: string, when: When, page: number) =>
    sendAuthed<Page<VendorBooking>>(`${vendorPath(vendorId)}?when=${when}&page=${page}`),
  /** All on one day, without cancelled ones. `personId` "": everyone. */
  dayOfVendor: (vendorId: string, date: string, personId: string) =>
    sendAuthed<VendorBooking[]>(
      `${vendorPath(vendorId)}day/?date=${date}${personId && `&provider_id=${encodeURIComponent(personId)}`}`),
  enter: (vendorId: string, input: EnteredBookingInput) =>
    sendAuthed<VendorBooking>(vendorPath(vendorId), { method: "POST", json: input }),
  moveTimesOfVendor: (vendorId: string, id: string) => moveTimes(`${vendorPath(vendorId)}${id}/time/`),
  moveOfVendor: (vendorId: string, id: string, input: MoveInput) =>
    sendAuthed<VendorBooking>(`${vendorPath(vendorId)}${id}/time/`, { method: "PUT", json: input }),
  setStatus: (vendorId: string, id: string, status: Exclude<BookingStatus, "confirmed">) =>
    sendAuthed<VendorBooking>(`${vendorPath(vendorId)}${id}/status/`, { method: "PUT", json: { status } }),
};
