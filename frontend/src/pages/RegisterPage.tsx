import { useState, type SubmitEvent } from "react";
import { Link, useLocation } from "react-router";
import { api, type Registration } from "../api";
import { browserLanguage, browserTimezone, LANGUAGES, TIMEZONES } from "../options";
import { loadRegistration, saveRegistration } from "../registrationStore";
import { DemoBox, ErrorMessage, Field, Resend, SelectField, text, useAction } from "../ui";

/** Sign-up steps 1 and 2. Step 3 is the link in the email: ConfirmEmailPage. */
export function RegisterPage() {
  const [registration, setRegistration] = useState(loadRegistration);
  const from = (useLocation().state as { from?: string } | null)?.from;
  const business = /^\/b\/([0-9a-f-]{36})(?:\?|$)/.exec(from ?? "")?.[1] ?? registration?.business;

  function update(next: Registration | null) {
    const saved = next && { ...next, business };
    saveRegistration(saved);
    setRegistration(saved);
  }

  if (!registration) return <DetailsStep onDone={update} />;
  const props = { registration, business, onDone: update, onRestart: () => update(null) };
  return registration.status === "awaiting_phone"
    ? <PhoneStep {...props} />
    : <EmailStep {...props} />;
}

function DetailsStep({ onDone }: { onDone: (registration: Registration) => void }) {
  const { pending, error, run } = useAction();
  const errors = error?.fields ?? {};
  const { state } = useLocation(); // where to go afterwards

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
          {/* In a new tab, so that the form keeps what was typed. */}
          <span>I accept the <a href="/terms" target="_blank">terms of service</a></span>
        </label>
        {errors.terms_accepted && <small className="field-error">{errors.terms_accepted}</small>}
        <p className="muted">
          How we use your data: <a href="/privacy" target="_blank">privacy policy</a>.
        </p>
        <button disabled={pending}>{pending ? "Sending code…" : "Continue"}</button>
      </form>
      <p>Already have an account? <Link to="/login" state={state}>Log in</Link></p>
    </section>
  );
}

interface StepProps {
  registration: Registration;
  business?: string; // the link in the email leads back to its page
  onDone: (registration: Registration) => void;
  onRestart: () => void;
}

function PhoneStep({ registration, business, onDone, onRestart }: StepProps) {
  const { pending, error, run } = useAction();

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const code = text(new FormData(event.currentTarget), "code").trim();
    void run(async () => onDone(await api.verifyPhone(registration.registration_id, code, business)));
  }

  return (
    <section className="card narrow">
      <p className="step">Step 2 of 3</p>
      <h1>Confirm your phone</h1>
      <p>Enter the 6-digit code we sent to <strong>{registration.phone_number}</strong>.</p>
      <DemoBox kind="SMS" to={registration.phone_number} message={registration.demo_message} />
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

function EmailStep({ registration, business, onDone, onRestart }: StepProps) {
  return (
    <section className="card narrow">
      <p className="step">Step 3 of 3</p>
      <h1>Check your email</h1>
      <p>
        We sent a link to <strong>{registration.email}</strong>. Open it to finish creating your
        account. It is valid until {new Date(registration.expires_at).toLocaleString("en-GB")}.
      </p>
      <DemoBox kind="email" to={registration.email} message={registration.demo_message} />
      <Resend label="Send the email again"
        action={async () => onDone(await api.resendEmail(registration.registration_id, business))} />
      <button className="link" onClick={onRestart}>Start again with other details</button>
    </section>
  );
}
