import type { SubmitEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { api } from "../api";
import { useAuth } from "../auth";
import { ErrorMessage, Field, text, useAction } from "../ui";

/** Opened from the link in the password reset email. */
export function ResetPasswordPage() {
  const [params] = useSearchParams();
  const uid = params.get("uid");
  const token = params.get("token");
  const { logout } = useAuth();
  const navigate = useNavigate();
  const { pending, error, run } = useAction();
  const errors = error?.fields ?? {};

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void run(async () => {
      const { detail } = await api.resetPassword({
        uid: uid ?? "",
        token: token ?? "",
        new_password: text(form, "new_password"),
        new_password_confirm: text(form, "new_password_confirm"),
      });
      logout(detail); // the server has ended all sessions
      await navigate("/login", { replace: true });
    });
  }

  return (
    <section className="card narrow">
      <h1>Choose a new password</h1>
      {!uid || !token ? <p className="message error" role="alert">This link is incomplete.</p> : (
        <>
          <ErrorMessage error={error} />
          <form onSubmit={submit}>
            <Field label="New password" name="new_password" type="password" autoComplete="new-password"
              hint="At least 8 characters." error={errors.new_password} />
            <Field label="Repeat new password" name="new_password_confirm" type="password"
              autoComplete="new-password" error={errors.new_password_confirm} />
            <button disabled={pending}>{pending ? "Saving…" : "Change password"}</button>
          </form>
        </>
      )}
      <p><Link to="/password/forgot">Request a new link</Link></p>
    </section>
  );
}
