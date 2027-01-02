/** What the reviews on the public page and those a business manages have in common. */
import { useState, type ReactNode } from "react";
import type { ReviewPage } from "../reviewsApi";
import { ErrorMessage, LoadStatus, useAction, useLoad } from "../ui";

export const formatDay = (value: string) => new Date(value).toLocaleDateString("en-GB", { dateStyle: "medium" });

export function Stars({ rating }: { rating: number }) {
  return (
    <span className="stars" role="img" aria-label={`${rating} out of 5 stars`}>
      {"★".repeat(rating)}{"☆".repeat(5 - rating)}
    </span>
  );
}

interface Shown {
  id: string;
  rating: number;
  text: string;
  created_at: string;
  edited_at: string | null;
  answer: string;
  answer_outdated: boolean;
}

/** `by`: who wrote it, and about which booking if the reader may know. */
export function ReviewText({ review, by }: { review: Shown; by: string }) {
  return (
    <div>
      <p><Stars rating={review.rating} /></p>
      <p className="muted">{by} · {formatDay(review.created_at)}{review.edited_at && " · edited"}</p>
      {review.text && <p className="pre-line">{review.text}</p>}
      {review.answer && (
        <div className="answer">
          <strong>Answer of the business</strong>
          {review.answer_outdated && <p className="muted">Written before the customer changed the review.</p>}
          <p className="pre-line">{review.answer}</p>
        </div>
      )}
    </div>
  );
}

/** Loads reviews page by page. `children` shows one of them, in a list. */
export function ReviewPages<T extends Shown>({ load, empty, children }: {
  load: (page: number) => Promise<ReviewPage<T>>;
  empty: ReactNode;
  children: (review: T, onChanged: (review: T) => void) => ReactNode;
}) {
  const { data, error: loadError, setData, reload } = useLoad(() => load(1));
  const [page, setPage] = useState(1);
  const { pending, error, run } = useAction();
  if (!data) return <LoadStatus error={loadError} reload={reload} />;
  if (data.average === null) return empty;

  const more = () => void run(async () => {
    const next = await load(page + 1);
    setPage(page + 1);
    // New reviews move others to the next page, so some may come twice.
    setData((all) => all && {
      ...next,
      results: [...all.results, ...next.results.filter(({ id }) => !all.results.some((r) => r.id === id))],
    });
  });
  const replace = (changed: T) => setData((all) => all && {
    ...all, results: all.results.map((review) => (review.id === changed.id ? changed : review)),
  });

  return (
    <>
      <p>
        <strong>{data.average.toFixed(1)} out of 5</strong>{" "}
        <span className="muted">({data.count} {data.count === 1 ? "review" : "reviews"})</span>
      </p>
      <ul className="list">{data.results.map((review) => <li key={review.id}>{children(review, replace)}</li>)}</ul>
      <ErrorMessage error={error} />
      {data.next && (
        <div className="actions">
          <button className="secondary" disabled={pending} onClick={more}>{pending ? "Loading…" : "Show more"}</button>
        </div>
      )}
    </>
  );
}
