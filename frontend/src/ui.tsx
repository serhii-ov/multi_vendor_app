/** Small building blocks shared by the pages. */
import { useEffect, useId, useState, type ComponentProps, type ReactNode } from "react";
import { ApiError, type DemoMessage } from "./api";

/** Runs an async action while tracking its pending state and error. */
export function useAction() {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  /** Resolves to true if the action succeeded. */
  async function run(action: () => Promise<void>): Promise<boolean> {
    setPending(true);
    setError(null);
    try {
      await action();
      return true;
    } catch (caught) {
      if (!(caught instanceof ApiError)) console.error(caught);
      setError(caught instanceof ApiError ? caught : new ApiError("Something went wrong.", 0));
      return false;
    } finally {
      setPending(false);
    }
  }
  return { pending, error, run, clearError: () => setError(null) };
}

/** Loads data when the component appears. Give the component a `key` to load for another id. */
export function useLoad<T>(load: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true; // ignore an answer that arrives after leaving the page
    setError(null);
    load()
      .then((result) => { if (active) setData(result); })
      .catch((caught: unknown) => {
        if (!(caught instanceof ApiError)) console.error(caught);
        if (active) setError(caught instanceof ApiError ? caught : new ApiError("Something went wrong.", 0));
      });
    return () => { active = false; };
  }, [attempt]);

  return { data, error, setData, reload: () => setAttempt((n) => n + 1) };
}

/** Shown in place of data that useLoad() does not have yet. */
export function LoadStatus({ error, reload }: { error: ApiError | null; reload: () => void }) {
  if (!error) return <p className="muted" role="status">Loading…</p>;
  return (
    <>
      <ErrorMessage error={error} />
      <div className="actions"><button className="secondary" onClick={reload}>Try again</button></div>
    </>
  );
}

export function ErrorMessage({ error }: { error: ApiError | null }) {
  return error && <p className="message error" role="alert">{error.message}</p>;
}

/** For demonstrations: shows the SMS or email that would otherwise only reach the phone or inbox. */
export function DemoBox({ kind, to, message }:
  { kind: "SMS" | "email"; to: string; message?: DemoMessage | null }) {
  return message && (
    <div className="message" role="status">
      <p className="muted">Demo {kind} to {to}</p>
      <p className="demo-text">{message.text}</p>
      {message.link && <p><a href={message.link}>Open the confirmation link</a></p>}
    </div>
  );
}

interface FieldProps {
  label: string;
  hint?: string;
  error?: string;
}

function FieldFrame({ id, label, hint, error, children }: FieldProps & { id: string; children: ReactNode }) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children}
      {(error || hint) && (
        <small id={`${id}-note`} className={error ? "field-error" : undefined}>{error || hint}</small>
      )}
    </div>
  );
}

export function Field({ label, hint, error, ...input }: FieldProps & ComponentProps<"input">) {
  const id = useId();
  return (
    <FieldFrame id={id} label={label} hint={hint} error={error}>
      <input
        required
        {...input}
        id={id}
        aria-invalid={Boolean(error)}
        aria-describedby={error || hint ? `${id}-note` : undefined}
      />
    </FieldFrame>
  );
}

export function SelectField({ label, hint, error, options, ...select }:
  FieldProps & ComponentProps<"select"> & { options: [value: string, text: string][] }) {
  const id = useId();
  return (
    <FieldFrame id={id} label={label} hint={hint} error={error}>
      <select
        {...select}
        id={id}
        aria-invalid={Boolean(error)}
        aria-describedby={error || hint ? `${id}-note` : undefined}
      >
        {options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
      </select>
    </FieldFrame>
  );
}

export function TextAreaField({ label, hint, error, ...textarea }: FieldProps & ComponentProps<"textarea">) {
  const id = useId();
  return (
    <FieldFrame id={id} label={label} hint={hint} error={error}>
      <textarea
        rows={3}
        {...textarea}
        id={id}
        aria-invalid={Boolean(error)}
        aria-describedby={error || hint ? `${id}-note` : undefined}
      />
    </FieldFrame>
  );
}

const RESEND_WAIT = 60; // seconds, as in REGISTRATION in config/settings.py

/** A button that sends a code or email again, after a pause. */
export function Resend({ label, action }: { label: string; action: () => Promise<void> }) {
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

/** Reads a text field from a submitted form. */
export const text = (form: FormData, name: string) => String(form.get(name) ?? "");
