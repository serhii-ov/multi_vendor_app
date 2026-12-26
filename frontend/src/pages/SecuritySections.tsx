/** Parts of the profile page: two-factor login, account activity and data export. */
import { useState, type SubmitEvent } from "react";
import { api, type TwoFactorSetup } from "../api";
import { downloadJson } from "../download";
import { EventList } from "../history";
import { ErrorMessage, Field, LoadStatus, text, useAction, useLoad } from "../ui";

export function TwoFactorSection() {
  const { data, error, reload } = useLoad(api.twoFactor);
  const [codes, setCodes] = useState<string[] | null>(null);

  function showCodes(recoveryCodes: string[]) {
    setCodes(recoveryCodes);
    reload();
  }

  return (
    <section className="card">
      <h2>Two-factor login {data?.enabled && <span className="badge ok">On</span>}</h2>
      {!data ? <LoadStatus error={error} reload={reload} />
        : codes ? <RecoveryCodes codes={codes} onDone={() => setCodes(null)} />
        : data.enabled
          ? <TurnedOn codesLeft={data.recovery_codes_left} onNewCodes={showCodes} onDisabled={reload} />
          : <TurnedOff onEnabled={showCodes} />}
    </section>
  );
}

function TurnedOff({ onEnabled }: { onEnabled: (codes: string[]) => void }) {
  const { pending, error, run } = useAction();
  const [open, setOpen] = useState(false);
  const [setup, setSetup] = useState<TwoFactorSetup | null>(null);

  function start(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const password = text(new FormData(event.currentTarget), "password");
    void run(async () => setSetup(await api.setUpTwoFactor(password)));
  }

  function confirm(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const code = text(new FormData(event.currentTarget), "code");
    void run(async () => onEnabled((await api.enableTwoFactor(code)).recovery_codes));
  }

  if (setup) {
    return (
      <form key="confirm" onSubmit={confirm}>
        <p>1. Scan this with an authenticator app, such as Google Authenticator or Aegis.</p>
        <img className="qr" src={setup.qr_code} alt="QR code for the authenticator app" />
        <p>
          On this phone? <a href={setup.url}>Open the app</a>, or enter this key by hand:{" "}
          <code>{setup.secret.match(/.{1,4}/g)?.join(" ")}</code>
        </p>
        <Field label="2. Enter the 6-digit code from the app" name="code" inputMode="numeric"
          autoComplete="one-time-code" autoFocus error={error?.message} />
        <div className="actions"><button disabled={pending}>{pending ? "Checking…" : "Turn on"}</button></div>
      </form>
    );
  }
  return (
    <>
      <p>Protects your account even if someone learns your password: logging in also needs a code from your phone.</p>
      {!open ? (
        <div className="actions"><button className="secondary" onClick={() => setOpen(true)}>Set up…</button></div>
      ) : (
        <form key="password" onSubmit={start}>
          {!error?.fields.password && <ErrorMessage error={error} />}
          <Field label="Enter your password to continue" name="password" type="password"
            autoComplete="current-password" autoFocus error={error?.fields.password} />
          <div className="actions">
            <button disabled={pending}>{pending ? "Checking…" : "Continue"}</button>
            <button type="button" className="secondary" disabled={pending} onClick={() => setOpen(false)}>Cancel</button>
          </div>
        </form>
      )}
    </>
  );
}

function TurnedOn({ codesLeft, onNewCodes, onDisabled }: {
  codesLeft: number;
  onNewCodes: (codes: string[]) => void;
  onDisabled: () => void;
}) {
  const { pending, error, run, clearError } = useAction();
  const [action, setAction] = useState<"codes" | "disable" | null>(null);

  function open(next: typeof action) {
    clearError();
    setAction(next);
  }

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const password = text(form, "password");
    const code = text(form, "code");
    void run(async () => {
      if (action === "codes") {
        onNewCodes((await api.renewRecoveryCodes(password, code)).recovery_codes);
      } else {
        await api.disableTwoFactor(password, code);
        onDisabled();
      }
    });
  }

  return (
    <>
      <p>Logging in needs a code from your authenticator app. Unused recovery codes: {codesLeft}.</p>
      {!action ? (
        <div className="actions">
          <button className="secondary" onClick={() => open("codes")}>New recovery codes…</button>
          <button className="secondary" onClick={() => open("disable")}>Turn off…</button>
        </div>
      ) : (
        <form key={action} onSubmit={submit}>
          {!error?.fields.password && <ErrorMessage error={error} />}
          <Field label="Password" name="password" type="password" autoComplete="current-password" autoFocus
            error={error?.fields.password} />
          <Field label="Code from the app, or a recovery code" name="code" autoComplete="one-time-code" />
          <div className="actions">
            <button className={action === "disable" ? "danger" : undefined} disabled={pending}>
              {action === "disable" ? "Turn off two-factor login" : "Create new codes"}
            </button>
            <button type="button" className="secondary" disabled={pending} onClick={() => open(null)}>Cancel</button>
          </div>
        </form>
      )}
    </>
  );
}

function RecoveryCodes({ codes, onDone }: { codes: string[]; onDone: () => void }) {
  return (
    <>
      <p className="message" role="status">
        Save these recovery codes now, they are not shown again. If you lose your phone, each of them
        lets you log in once.
      </p>
      <pre>{codes.join("\n")}</pre>
      <div className="actions"><button onClick={onDone}>I have saved them</button></div>
    </>
  );
}

export function DataSection() {
  const { pending, error, run } = useAction();
  const [showActivity, setShowActivity] = useState(false);
  return (
    <section className="card">
      <h2>Your data and activity</h2>
      <p>Download everything we store about you, or check when your account was used in the last 180 days.</p>
      <ErrorMessage error={error} />
      <div className="actions">
        <button className="secondary" disabled={pending}
          onClick={() => void run(async () => downloadJson(await api.exportAccount(), "my-data"))}>
          {pending ? "Preparing…" : "Download my data"}
        </button>
        <button className="secondary" onClick={() => setShowActivity(!showActivity)}>
          {showActivity ? "Hide activity" : "Show activity"}
        </button>
      </div>
      {showActivity && <EventList showActor={false} load={api.activity} />}
    </section>
  );
}
