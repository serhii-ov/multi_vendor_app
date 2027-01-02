import { useState, type SubmitEvent } from "react";
import { Link } from "react-router";
import { api, type DemoMessage } from "../api";
import { DemoBox, ErrorMessage, Field, text, useAction } from "../ui";

/** Asks for a password reset link. The next step is the link in the email: ResetPasswordPage. */
export function ForgotPasswordPage() {
  const { pending, error, run } = useAction();
  const [answer, setAnswer] = useState<{ email: string; detail: string; demo_message: DemoMessage | null }>();

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const email = text(new FormData(event.currentTarget), "email");
    void run(async () => setAnswer({ email, ...await api.requestPasswordReset(email) }));
  }

  return (
    <section className="card narrow">
      <h1>Forgot your password?</h1>
      {answer ? (
        <>
          <p className="message" role="status">{answer.detail}</p>
          <DemoBox kind="email" to={answer.email} message={answer.demo_message} />
        </>
      ) : (
        <>
          <p>Enter your email and we will send you a link to choose a new password.</p>
          {!error?.fields.email && <ErrorMessage error={error} />}
          <form onSubmit={submit}>
            <Field label="Email" name="email" type="email" autoComplete="username" error={error?.fields.email} />
            <button disabled={pending}>{pending ? "Sending…" : "Send link"}</button>
          </form>
        </>
      )}
      <p><Link to="/login">Back to log in</Link></p>
    </section>
  );
}
