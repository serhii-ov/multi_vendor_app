import type { SubmitEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { api } from "../api";
import { useAuth } from "../auth";
import { saveRegistration } from "../registrationStore";
import { ErrorMessage, Field, text, useAction } from "../ui";

/**
 * Sign-up step 3: opened from the link in the email. The password proves that the person who
 * opened the link also signed up, and not someone else with this person's email address.
 */
export function ConfirmEmailPage() {
  const [params] = useSearchParams();
  const token = params.get("token");
  const business = /^[0-9a-f-]{36}$/.exec(params.get("business") ?? "")?.[0];
  const { startSession } = useAuth();
  const navigate = useNavigate();
  const { pending, error, run } = useAction();

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const password = text(new FormData(event.currentTarget), "password");
    void run(async () => {
      const { user, ...tokens } = await api.confirmEmail(token ?? "", password);
      saveRegistration(null);
      startSession(tokens, user);
      // Back to the business where they wanted to book
      await navigate(business ? `/b/${business}` : "/", { replace: true }); // also drops the token from the address bar
    });
  }

  return (
    <section className="card narrow">
      <h1>Confirm your email</h1>
      {!token ? <p className="message error" role="alert">This link is incomplete.</p> : (
        <>
          <p>Enter the password you chose when signing up to finish creating your account.</p>
          <p className="muted">Did not sign up? Close this page, and no account is created.</p>
          <ErrorMessage error={error} />
          <form onSubmit={submit}>
            <Field label="Password" name="password" type="password" autoComplete="current-password"
              autoFocus error={error?.fields.password} />
            <button disabled={pending}>{pending ? "Confirming…" : "Confirm email"}</button>
          </form>
        </>
      )}
      <p>Already confirmed? <Link to="/login">Log in</Link>. Forgot the password? <Link to="/register">Sign up again</Link>.</p>
    </section>
  );
}
