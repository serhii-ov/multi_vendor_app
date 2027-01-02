import { useState, type SubmitEvent } from "react";
import { reviewsApi, type MyReview as Review } from "../reviewsApi";
import { ErrorMessage, SelectField, text, TextAreaField, useAction } from "../ui";
import { ReviewText } from "./Reviews";

const RATINGS: [string, string][] = [
  ["", "Choose"], ["5", "★★★★★ Excellent"], ["4", "★★★★ Good"], ["3", "★★★ Average"], ["2", "★★ Poor"], ["1", "★ Bad"],
];

/** The review of one booking, for the customer. `isOpen`: it can be written or changed now. */
export function MyReview({ bookingId, label, review, isOpen, onChanged }: {
  bookingId: string;
  label: string; // which booking, for screen readers
  review?: Review;
  isOpen: boolean;
  onChanged: (review: Review | null) => void;
}) {
  const [editing, setEditing] = useState(false);
  const { pending, error, run } = useAction();
  const rating = review?.rating ?? null;
  const canEdit = isOpen && review?.status !== "removed";
  if (!review && !canEdit) return null;

  function save(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void run(async () => {
      onChanged(await reviewsApi.save(bookingId, { rating: Number(text(form, "rating")), text: text(form, "text") }));
      setEditing(false);
    });
  }

  function remove() {
    if (!window.confirm("Delete your review and the answer to it?")) return;
    void run(async () => {
      await reviewsApi.remove(bookingId);
      // That we have removed it stays visible.
      onChanged(review?.status === "removed" ? { ...review, rating: null, text: "", answer: "" } : null);
    });
  }

  if (editing) {
    return (
      <form onSubmit={save}>
        <SelectField label="Your rating" name="rating" required options={RATINGS}
          defaultValue={rating ?? ""} error={error?.fields.rating} />
        <TextAreaField label="Your review (optional)" name="text" maxLength={2000} defaultValue={review?.text}
          error={error?.fields.text}
          hint="Everyone can read it, with your first name. Write about the service; please do not name people or write about anyone's health." />
        <ErrorMessage error={error} />
        <div className="actions">
          <button disabled={pending}>{pending ? "Saving…" : review ? "Save" : "Publish"}</button>
          <button type="button" className="secondary" disabled={pending} onClick={() => setEditing(false)}>Cancel</button>
        </div>
      </form>
    );
  }
  return (
    <>
      {review && rating !== null && <ReviewText review={{ ...review, rating }} by="Your review" />}
      {review?.status === "pending" && (
        <p className="message" role="status">We check this review before others can see it, and email you then.</p>
      )}
      {review?.status === "removed" && <p className="message error">We have removed this review: {review.note}</p>}
      <ErrorMessage error={error} />
      <div className="actions">
        {canEdit && (
          <button className="secondary" disabled={pending} aria-label={`${review ? "Edit the" : "Write a"} review of ${label}`}
            onClick={() => setEditing(true)}>
            {review ? "Edit review" : "Write a review"}
          </button>
        )}
        {rating !== null && (
          <button className="secondary" disabled={pending} aria-label={`Delete the review of ${label}`} onClick={remove}>
            Delete review
          </button>
        )}
      </div>
    </>
  );
}
