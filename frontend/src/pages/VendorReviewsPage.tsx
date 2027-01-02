import { useState, type SubmitEvent } from "react";
import { Link, useParams } from "react-router";
import { reviewsApi, type VendorReview } from "../reviewsApi";
import { ErrorMessage, text, TextAreaField, useAction } from "../ui";
import { formatDay, ReviewPages, ReviewText } from "./Reviews";

/** Reviews of a business, for its owner and admins. */
export function VendorReviewsPage() {
  const { vendorId = "" } = useParams();
  return (
    <>
      <p><Link to={`/businesses/${vendorId}`}>← Back to the business</Link></p>
      <section className="card">
        <h1>Reviews</h1>
        <p className="muted">
          Customers can write one until 30 days after a booking. If a review breaks the terms of
          service, report it and we will check it. A bad opinion alone is not a reason to remove it.
        </p>
        <ReviewPages key={vendorId} load={(page) => reviewsApi.ofVendor(vendorId, page)} empty={<p>There are no reviews yet.</p>}>
          {(review, onChanged) => <Item vendorId={vendorId} review={review} onChanged={onChanged} />}
        </ReviewPages>
      </section>
    </>
  );
}

function Item({ vendorId, review, onChanged }: {
  vendorId: string;
  review: VendorReview;
  onChanged: (review: VendorReview) => void;
}) {
  const [form, setForm] = useState<"answer" | "report" | null>(null);
  const { pending, error, run, clearError } = useAction();
  const open = (next: typeof form) => {
    clearError();
    setForm(next);
  };

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = text(new FormData(event.currentTarget), "text");
    void run(async () => {
      onChanged(await reviewsApi[form!](vendorId, review, value));
      setForm(null);
    });
  }

  return (
    <div className="stack">
      <ReviewText review={review}
        by={`${review.customer_name}, ${review.service_name} on ${formatDay(review.starts_at)}`} />
      {review.answered_at && !review.answer && <p className="muted">We have removed your answer.</p>}
      {review.reported_at && (
        <p className="muted">{`Reported on ${formatDay(review.reported_at)}.`}</p>
      )}
      {form ? (
        <form key={form} onSubmit={submit}>
          {form === "answer" ? (
            <TextAreaField label="Your answer" name="text" required maxLength={2000} error={error?.fields.answer}
              hint="Everyone can read it. You cannot change it later, unless the customer changes the review. Do not write anything private about the customer." />
          ) : (
            <TextAreaField label="What is wrong with this review?" name="text" required maxLength={500}
              error={error?.fields.reason} hint="Only we read this. The review stays visible until we decide." />
          )}
          <ErrorMessage error={error} />
          <div className="actions">
            <button disabled={pending}>{pending ? "Sending…" : form === "answer" ? "Publish answer" : "Report"}</button>
            <button type="button" className="secondary" disabled={pending} onClick={() => open(null)}>Cancel</button>
          </div>
        </form>
      ) : (review.can_answer || review.can_report) && (
        <div className="actions">
          {review.can_answer && (
            <button className="secondary" onClick={() => open("answer")}>{review.answer ? "Replace answer" : "Answer"}</button>
          )}
          {review.can_report && <button className="secondary" onClick={() => open("report")}>Report</button>}
        </div>
      )}
    </div>
  );
}
