/** Part of the profile page: changing the email or phone number, confirmed with a code. */
import { useState, type SubmitEvent } from "react";
import { api, type DemoMessage, type User } from "../api";
import { useAuth } from "../auth";
import { DemoBox, ErrorMessage, Field, Resend, text, useAction } from "../ui";

type Kind = "email" | "phone";

export function ContactSection({ user }: { user: User }) {
  const [open, setOpen] = useState<Kind | null>(null);
  const [saved, setSaved] = useState("");

  function start(kind: Kind) {
    setSaved("");
    setOpen(kind);
  }

  return (
    <section className="card">
      <h2>Email and phone</h2>
      {open ? (
        <ChangeForm key={open} kind={open} onCancel={() => setOpen(null)}
          onSaved={() => {
            setSaved(open === "email"
              ? "Email changed. Use the new address the next time you log in."
              : "Phone number changed.");
            setOpen(null);
          }} />
      ) : (
        <>
          <p>We send a code to the new address or number. The old one stays until you enter the code.</p>
          {saved && <p className="message" role="status">{saved}</p>}
          <div className="actions">
            <button className="secondary" onClick={() => start("email")}>Change email…</button>
            <button className="secondary" onClick={() => start("phone")}>
              {user.phone_number ? "Change phone…" : "Add phone…"}
            </button>
          </div>
        </>
      )}
    </section>
  );
}

function ChangeForm({ kind, onCancel, onSaved }: { kind: Kind; onCancel: () => void; onSaved: () => void }) {
  const { updateUser } = useAuth();
  const { pending, error, run } = useAction();
  // The password is kept only while this form is open, to send the code again.
  const [sent, setSent] = useState<{ value: string; password: string } | null>(null);
  const [demo, setDemo] = useState<DemoMessage | null>(null);
  const isEmail = kind === "email";
  const errors = error?.fields ?? {};

  async function sendCode(value: string, password: string) {
    setDemo(await (isEmail ? api.changeEmail(value, password) : api.changePhone(value, password)));
  }

  function start(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const next = { value: text(form, "value").trim(), password: text(form, "password") };
    void run(async () => {
      await sendCode(next.value, next.password);
      setSent(next);
    });
  }

  function confirm(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const code = text(new FormData(event.currentTarget), "code").trim();
    void run(async () => {
      updateUser(isEmail ? await api.confirmNewEmail(code) : await api.confirmNewPhone(code));
      onSaved();
    });
  }

  if (sent) {
    return (
      <>
        <p>Enter the 6-digit code we sent to <strong>{sent.value}</strong>.</p>
        <DemoBox kind={isEmail ? "email" : "SMS"} to={sent.value} message={demo} />
        <ErrorMessage error={error} />
        <form key="code" onSubmit={confirm}>
          <Field label="Code" name="code" inputMode="numeric" autoComplete="one-time-code" autoFocus
            pattern="\s*\d{6}\s*" title="6 digits" error={errors.code} />
          <div className="actions">
            <button disabled={pending}>{pending ? "Checking…" : "Confirm"}</button>
            <button type="button" className="secondary" disabled={pending} onClick={onCancel}>Cancel</button>
          </div>
        </form>
        <Resend label="Send a new code"
          action={() => sendCode(sent.value, sent.password)} />
      </>
    );
  }
  return (
    <form key="value" onSubmit={start}>
      <ErrorMessage error={error} />
      {isEmail ? (
        <Field label="New email" name="value" type="email" autoComplete="email" autoFocus error={errors.email} />
      ) : (
        <Field label="New phone number" name="value" type="tel" maxLength={32} autoComplete="tel" autoFocus
          placeholder="+380501234567" hint="With country code. We will text you a code."
          error={errors.phone_number} />
      )}
      <Field label="Your password" name="password" type="password" autoComplete="current-password"
        error={errors.password} />
      <div className="actions">
        <button disabled={pending}>{pending ? "Sending code…" : "Send code"}</button>
        <button type="button" className="secondary" disabled={pending} onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
