/** Typed calls of the reviews/ app. Types match reviews/serializers.py. */
import { send, sendAuthed, type Page } from "./api";

interface Review {
  id: string;
  rating: number; // 1 to 5
  text: string;
  created_at: string;
  edited_at: string | null;
  answer: string;
  answered_at: string | null; // set without an answer: we have removed it
}

export interface PublicReview extends Review {
  author: string; // the first name. Empty: the account is deleted
}

export interface MyReview extends Review {
  booking_id: string;
  status: "pending" | "published" | "removed";
  note: string; // why it was removed
}

export interface VendorReview extends Review {
  customer_name: string;
  service_name: string;
  starts_at: string;
  reported_at: string | null;
  can_report: boolean;
}

/** `average` is that of all published reviews, null if there are none. */
export type ReviewPage<T> = Page<T> & { average: number | null };

export type ReviewInput = Pick<Review, "rating" | "text">;

const vendorPath = (vendorId: string) => `/vendors/${encodeURIComponent(vendorId)}/reviews/`;

export const reviewsApi = {
  ofBusiness: (vendorId: string, page: number) =>
    send<ReviewPage<PublicReview>>(`/public/vendors/${encodeURIComponent(vendorId)}/reviews/?page=${page}`),

  /** `open`: ids of the bookings whose review can be written or changed now. */
  mine: () => sendAuthed<{ reviews: MyReview[]; open: string[] }>("/reviews/"),
  save: (bookingId: string, input: ReviewInput) =>
    sendAuthed<MyReview>(`/bookings/${bookingId}/review/`, { method: "PUT", json: input }),
  remove: (bookingId: string) => sendAuthed<void>(`/bookings/${bookingId}/review/`, { method: "DELETE" }),

  /** For the owner and admins. */
  ofVendor: (vendorId: string, page: number) =>
    sendAuthed<ReviewPage<VendorReview>>(`${vendorPath(vendorId)}?page=${page}`),
  answer: (vendorId: string, id: string, answer: string) =>
    sendAuthed<VendorReview>(`${vendorPath(vendorId)}${id}/answer/`, { method: "POST", json: { answer } }),
  report: (vendorId: string, id: string, reason: string) =>
    sendAuthed<VendorReview>(`${vendorPath(vendorId)}${id}/report/`, { method: "POST", json: { reason } }),
};
