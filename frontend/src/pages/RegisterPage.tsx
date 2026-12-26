import { useEffect, useState, type SubmitEvent } from "react";
import { Link } from "react-router";
import { api, type Registration } from "../api";
import { browserLanguage, browserTimezone, LANGUAGES, TIMEZONES } from "../options";
import { loadRegistration, saveRegistration } from "../registrationStore";
import { ErrorMessage, Field, SelectField, text, useAction } from "../ui";

const RESEND_WAIT = 60; // seconds, as in REGISTRATION in config/settings.py

/** Sign-up steps 1 and 2. Step 3 is the link in the email: ConfirmEmailPage. */
export function RegisterPage() {
  const [registration, setRegistration] = useState(loadRegistration);

  function update(next: Registration | null) {
    saveRegistration(next);
    setRegistration(next);
  }

  if (!registration) return <DetailsStep onDone={update} />;
  const props = { registration, onDone: update, onRestart: () => update(null) };
  return registration.status === "awaiting_phone"
    ? <PhoneStep {...props} />
    : <EmailStep {...props} />;
}

function DetailsStep({ onDone }: { onDone: (registration: Registration) => void }) {
  const { pending, error, run } = useAction();
  const errors = error?.fields ?? {};

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void run(async () => onDone(await api.register({
      email: text(form, "email"),
      phone_number: text(form, "phone_number"),
      first_name: text(form, "first_name"),
      last_name: text(form, "last_name"),
      password: text(form, "password"),
      password_confirm: text(form, "password_confirm"),
      terms_accepted: form.has("terms_accepted"),
      language: text(form, "language"),
      timezone: text(form, "timezone"),
    })));
  }

  return (
    <section className="card">
      <p className="step">Step 1 of 3</p>
      <h1>Create your account</h1>
      <ErrorMessage error={error} />
      <form onSubmit={submit}>
        <div className="row">
          <Field label="First name" name="first_name" maxLength={150} autoComplete="given-name" error={errors.first_name} />
          <Field label="Last name" name="last_name" maxLength={150} autoComplete="family-name" error={errors.last_name} />
        </div>
        <Field label="Email" name="email" type="email" autoComplete="email" error={errors.email} />
        <Field label="Phone number" name="phone_number" type="tel" maxLength={32} autoComplete="tel"
          placeholder="+380501234567" hint="With country code. We will text you a code." error={errors.phone_number} />
        <div className="row">
          <Field label="Password" name="password" type="password" autoComplete="new-password"
            hint="At least 8 characters." error={errors.password} />
          <Field label="Repeat password" name="password_confirm" type="password" autoComplete="new-password"
            error={errors.password_confirm} />
        </div>
        <div className="row">
          <SelectField label="Language" name="language" options={LANGUAGES}
            defaultValue={browserLanguage()} error={errors.language} />
          <SelectField label="Time zone" name="timezone" options={TIMEZONES.map((z) => [z, z])}
            defaultValue={browserTimezone()} error={errors.timezone} />
        </div>
        <label className="checkbox">
          <input type="checkbox" name="terms_accepted" required />
          I accept the terms of service
        </label>
        {errors.terms_accepted && <small className="field-error">{errors.terms_accepted}</small>}
        <button disabled={pending}>{pending ? "Sending code…" : "Continue"}</button>
      </form>
      <p>Already have an account? <Link to="/login">Log in</Link></p>
    </section>
  );
}

interface StepProps {
  registration: Registration;
  onDone: (registration: Registration) => void;
  onRestart: () => void;
}

function PhoneStep({ registration, onDone, onRestart }: StepProps) {
  const { pending, error, run } = useAction();

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const code = text(new FormData(event.currentTarget), "code").trim();
    void run(async () => onDone(await api.verifyPhone(registration.registration_id, code)));
  }

  return (
    <section className="card narrow">
      <p className="step">Step 2 of 3</p>
      <h1>Confirm your phone</h1>
      <p>Enter the 6-digit code we sent to <strong>{registration.phone_number}</strong>.</p>
      <ErrorMessage error={error} />
      <form onSubmit={submit}>
        <Field label="Code" name="code" inputMode="numeric" autoComplete="one-time-code" autoFocus
          pattern="\s*\d{6}\s*" title="6 digits" error={error?.fields.code} />
        <button disabled={pending}>{pending ? "Checking…" : "Confirm"}</button>
      </form>
      <Resend label="Send a new code"
        action={async () => onDone(await api.resendCode(registration.registration_id))} />
      <button className="link" onClick={onRestart}>Start again with other details</button>
    </section>
  );
}

function EmailStep({ registration, onDone, onRestart }: StepProps) {
  return (
    <section className="card narrow">
      <p className="step">Step 3 of 3</p>
      <h1>Check your email</h1>
      <p>
        We sent a link to <strong>{registration.email}</strong>. Open it to finish creating your
        account. It is valid until {new Date(registration.expires_at).toLocaleString("en-GB")}.
      </p>
      <Resend label="Send the email again"
        action={async () => onDone(await api.resendEmail(registration.registration_id))} />
      <button className="link" onClick={onRestart}>Start again with other details</button>
    </section>
  );
}

function Resend({ label, action }: { label: string; action: () => Promise<void> }) {
  const { pending, error, run } = useAction();
  const [wait, setWait] = useState(RESEND_WAIT);
  const [sent, setSent] = useState(false);

  useEffect(() => {
    if (wait <= 0) return;
    const timer = setTimeout(() => setWait(wait - 1), 1000);
    return () => clearTimeout(timer);
  }, [wait]);

  async function resend() {
    setSent(false);
    if (await run(action)) {
      setSent(true);
      setWait(RESEND_WAIT);
    }
  }

  return (
    <>
      <ErrorMessage error={error} />
      {sent && <p className="message" role="status">Sent.</p>}
      <button className="secondary" disabled={pending || wait > 0} onClick={() => void resend()}>
        {wait > 0 ? `${label} (${wait}s)` : label}
      </button>
    </>
  );
}
