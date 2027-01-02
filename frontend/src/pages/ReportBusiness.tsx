import { useState, type SubmitEvent } from "react";
import { useAuth } from "../auth";
import { ErrorMessage, Field, SelectField, text, TextAreaField, useAction } from "../ui";
import { vendorsApi } from "../vendorsApi";

const REASONS: [string, string][] = [
  ["", "Choose"],
  ["pretending", "It pretends to be someone else"],
  ["misleading", "Wrong or misleading information"],
  ["offensive", "Offensive content"],
  ["illegal", "Something illegal"],
  ["other", "Something else"],
];

/** Tells the administrators that a business breaks the rules. Works without logging in. */
export function ReportBusiness({ vendorId }: { vendorId: string }) {
  const { user } = useAuth();
  const [state, setState] = useState<"closed" | "open" | "sent">("closed");
  const { pending, error, run } = useAction();
  const errors = error?.fields ?? {};

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const input = { reason: text(form, "reason"), text: text(form, "text") };
    void run(async () => {
      await vendorsApi.complain(vendorId, user ? input : { ...input, email: text(form, "email") }, Boolean(user));
      setState("sent");
    });
  }

  if (state === "sent") {
    return <p className="message" role="status">Thank you. We will look at it, and write to you if we have questions.</p>;
  }
  if (state === "closed") {
    return (
      <div className="actions">
        <button className="link" onClick={() => setState("open")}>Report this business</button>
      </div>
    );
  }
  return (
    <section className="card">
      <h2>Report this business</h2>
      <p className="muted">
        Only we read this; the business does not learn who wrote it. For a problem with a booking,
        please contact the business first.
      </p>
      <form onSubmit={submit}>
        <SelectField label="What is wrong?" name="reason" required options={REASONS} defaultValue="" error={errors.reason} />
        <TextAreaField label="Please describe it" name="text" required maxLength={2000} error={errors.text} />
        {!user && <Field label="Your email address" name="email" type="email" autoComplete="email" error={errors.email} />}
        <ErrorMessage error={error} />
        <div className="actions">
          <button disabled={pending}>{pending ? "Sending…" : "Send"}</button>
          <button type="button" className="secondary" disabled={pending} onClick={() => setState("closed")}>Cancel</button>
        </div>
      </form>
    </section>
  );
}
