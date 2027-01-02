import { useState, type ChangeEvent, type SubmitEvent } from "react";
import { api, type User } from "../api";
import { useAuth } from "../auth";
import { LANGUAGES, TIMEZONE_OPTIONS, withCurrent } from "../options";
import { ContactSection } from "./ContactSection";
import { DataSection, TwoFactorSection } from "./SecuritySections";
import { ErrorMessage, Field, SelectField, text, useAction } from "../ui";

export function ProfilePage() {
  const { user } = useAuth();
  if (!user) return null;
  return (
    <>
      <AccountSection user={user} />
      <DetailsSection user={user} />
      <ContactSection user={user} />
      <PasswordSection user={user} />
      <TwoFactorSection />
      <SessionsSection />
      <DataSection />
      <DeleteSection />
    </>
  );
}

function AccountSection({ user }: { user: User }) {
  const { updateUser } = useAuth();
  const { pending, error, run } = useAction();

  function upload(event: ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget;
    const file = input.files?.[0];
    if (!file) return;
    void run(async () => updateUser(await api.uploadAvatar(file)))
      .then(() => { input.value = ""; }); // so the same file can be picked again
  }

  return (
    <section className="card">
      <div className="account">
        {user.avatar
          ? <img className="avatar" src={user.avatar} alt="Your avatar" />
          : <div className="avatar" aria-hidden="true">{user.first_name.slice(0, 1)}{user.last_name.slice(0, 1)}</div>}
        <div>
          <h1>{user.full_name}</h1>
          <p>{user.email} <Badge ok={user.is_email_verified} /></p>
          <p>{user.phone_number ?? "No phone number"} {user.phone_number && <Badge ok={user.is_phone_verified} />}</p>
          <p className="muted">Member since {new Date(user.created_at).toLocaleDateString("en-GB")}</p>
        </div>
      </div>
      {error && <p className="message error" role="alert">{error.fields.avatar ?? error.message}</p>}
      <div className="actions">
        <label className="button secondary">
          {pending ? "Saving…" : "Upload photo"}
          <input className="visually-hidden" type="file" accept="image/jpeg,image/png,image/webp" disabled={pending} onChange={upload} />
        </label>
        {user.avatar && (
          <button className="secondary" disabled={pending}
            onClick={() => void run(async () => updateUser(await api.removeAvatar()))}>
            Remove photo
          </button>
        )}
      </div>
    </section>
  );
}

const Badge = ({ ok }: { ok: boolean }) => (
  <span className={ok ? "badge ok" : "badge"}>{ok ? "Verified" : "Not verified"}</span>
);

function DetailsSection({ user }: { user: User }) {
  const { updateUser } = useAuth();
  const { pending, error, run } = useAction();
  const [saved, setSaved] = useState(false);
  const errors = error?.fields ?? {};

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void run(async () => {
      updateUser(await api.updateMe({
        first_name: text(form, "first_name"),
        last_name: text(form, "last_name"),
        language: text(form, "language"),
        timezone: text(form, "timezone"),
        wants_review_emails: form.has("wants_review_emails"),
      }));
    }).then(setSaved);
  }

  return (
    <section className="card">
      <h2>Your details</h2>
      <ErrorMessage error={error} />
      <form onSubmit={submit} onChange={() => setSaved(false)}>
        <div className="row">
          <Field label="First name" name="first_name" maxLength={150} autoComplete="given-name"
            defaultValue={user.first_name} error={errors.first_name} />
          <Field label="Last name" name="last_name" maxLength={150} autoComplete="family-name"
            defaultValue={user.last_name} error={errors.last_name} />
        </div>
        <div className="row">
          <SelectField label="Language" name="language" options={LANGUAGES}
            defaultValue={user.language} error={errors.language} />
          <SelectField label="Time zone" name="timezone" options={withCurrent(TIMEZONE_OPTIONS, user.timezone)}
            defaultValue={user.timezone} error={errors.timezone} />
        </div>
        <label className="checkbox">
          <input type="checkbox" name="wants_review_emails" defaultChecked={user.wants_review_emails} />
          Ask me for reviews: one email after my first booking at a business
        </label>
        <button disabled={pending}>{pending ? "Saving…" : "Save changes"}</button>
        {saved && <p className="message" role="status">Changes saved.</p>}
      </form>
    </section>
  );
}

function PasswordSection({ user }: { user: User }) {
  const { startSession } = useAuth();
  const { pending, error, run } = useAction();
  const [saved, setSaved] = useState(false);
  const errors = error?.fields ?? {};

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    void run(async () => {
      startSession(await api.changePassword({
        current_password: text(form, "current_password"),
        new_password: text(form, "new_password"),
        new_password_confirm: text(form, "new_password_confirm"),
      }), user);
      element.reset();
    }).then(setSaved);
  }

  return (
    <section className="card">
      <h2>Change password</h2>
      <p>This logs you out on all other devices.</p>
      <ErrorMessage error={error} />
      <form onSubmit={submit} onChange={() => setSaved(false)}>
        <Field label="Current password" name="current_password" type="password"
          autoComplete="current-password" error={errors.current_password} />
        <div className="row">
          <Field label="New password" name="new_password" type="password" autoComplete="new-password"
            hint="At least 8 characters." error={errors.new_password} />
          <Field label="Repeat new password" name="new_password_confirm" type="password"
            autoComplete="new-password" error={errors.new_password_confirm} />
        </div>
        <button disabled={pending}>{pending ? "Saving…" : "Change password"}</button>
        {saved && <p className="message" role="status">Password changed.</p>}
      </form>
    </section>
  );
}

function SessionsSection() {
  const { logout } = useAuth();
  const { pending, error, run } = useAction();
  return (
    <section className="card">
      <h2>Log out on all devices</h2>
      <p>Use this if you lost a device or forgot to log out somewhere. You will be logged out here too.</p>
      <ErrorMessage error={error} />
      <div className="actions">
        <button className="secondary" disabled={pending}
          onClick={() => void run(async () => {
            await api.logoutAll();
            logout("You have been logged out on all devices.");
          })}>
          {pending ? "Logging out…" : "Log out on all devices"}
        </button>
      </div>
    </section>
  );
}

function DeleteSection() {
  const { logout } = useAuth();
  const { pending, error, run } = useAction();
  const [open, setOpen] = useState(false);

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const password = text(new FormData(event.currentTarget), "password");
    void run(async () => {
      await api.deleteAccount(password);
      logout("Your account has been deleted.");
    });
  }

  return (
    <section className="card">
      <h2>Delete account</h2>
      <p>This erases your personal data and closes your account at once, together with any business you own. It cannot be undone. To keep a business running, transfer its ownership first: Businesses → Team.</p>
      {!open && <button className="danger" onClick={() => setOpen(true)}>Delete my account…</button>}
      {open && (
        <form onSubmit={submit}>
          {!error?.fields.password && <ErrorMessage error={error} />}
          <Field label="Enter your password to confirm" name="password" type="password"
            autoComplete="current-password" autoFocus error={error?.fields.password} />
          <div className="actions">
            <button className="danger" disabled={pending}>{pending ? "Deleting…" : "Delete permanently"}</button>
            <button type="button" className="secondary" disabled={pending} onClick={() => setOpen(false)}>Cancel</button>
          </div>
        </form>
      )}
    </section>
  );
}
