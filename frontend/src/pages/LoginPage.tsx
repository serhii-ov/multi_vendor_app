import { useState, type SubmitEvent } from "react";
import { Link, useLocation } from "react-router";
import { ApiError } from "../api";
import { useAuth } from "../auth";
import { ErrorMessage, Field, text, useAction } from "../ui";

export function LoginPage() {
  const { login, notice } = useAuth();
  const { state } = useLocation(); // where to go afterwards
  const { pending, error, run } = useAction();
  const [needsCode, setNeedsCode] = useState(false);

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void run(async () => {
      try {
        await login(text(form, "email"), text(form, "password"), text(form, "code"));
      } catch (caught) {
        if (!(caught instanceof ApiError) || caught.code !== "two_factor_required") throw caught;
        setNeedsCode(true); // the password was right: ask for the code and send all three
      }
    });
  }

  return (
    <section className="card narrow">
      <h1>Log in</h1>
      {notice && !error && <p className="message" role="status">{notice}</p>}
      <ErrorMessage error={error} />
      <form onSubmit={submit}>
        <Field label="Email" name="email" type="email" autoComplete="username" />
        <Field label="Password" name="password" type="password" autoComplete="current-password" />
        {needsCode && (
          <Field label="Code from your authenticator app" name="code" autoComplete="one-time-code" autoFocus
            hint="Lost your phone? Enter one of your recovery codes." />
        )}
        <button disabled={pending}>{pending ? "Logging in…" : "Log in"}</button>
      </form>
      <p><Link to="/password/forgot">Forgot your password?</Link></p>
      <p>No account yet? <Link to="/register" state={state}>Sign up</Link></p>
    </section>
  );
}
