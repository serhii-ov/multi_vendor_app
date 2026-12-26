import { useEffect, useRef } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { api } from "../api";
import { useAuth } from "../auth";
import { saveRegistration } from "../registrationStore";
import { ErrorMessage, useAction } from "../ui";

/** Sign-up step 3: opened from the link in the email. */
export function ConfirmEmailPage() {
  const token = useSearchParams()[0].get("token");
  const { startSession } = useAuth();
  const navigate = useNavigate();
  const { pending, error, run } = useAction();
  const started = useRef(false);

  function confirm() {
    void run(async () => {
      const { user, ...tokens } = await api.confirmEmail(token ?? "");
      saveRegistration(null);
      startSession(tokens, user);
      await navigate("/", { replace: true }); // also drops the token from the address bar
    });
  }

  useEffect(() => {
    // The token works once, and StrictMode runs effects twice in development.
    if (!token || started.current) return;
    started.current = true;
    confirm();
  }, []);

  const canRetry = error && (error.status === 0 || error.status >= 500);
  return (
    <section className="card narrow">
      <h1>Confirming your email</h1>
      {!token && <p className="message error" role="alert">This link is incomplete.</p>}
      {token && !error && <p role="status">One moment…</p>}
      <ErrorMessage error={error} />
      {canRetry && <button disabled={pending} onClick={confirm}>Try again</button>}
      {(error || !token) && (
        <p>Already confirmed? <Link to="/login">Log in</Link> or <Link to="/register">sign up</Link>.</p>
      )}
    </section>
  );
}
