/** What the terms of service and the privacy policy share. */
import type { ReactNode } from "react";

/** Who runs the website. While anything is in [brackets], the pages say that they are drafts. */
export const OPERATOR = {
  name: "[company name]",
  address: "[registered address]",
  email: "[contact email]",
  country: "[country]", // whose law applies
};

/** Companies that handle data for us. Fill in when the website goes online. */
export const PROVIDERS = {
  hosting: "[hosting company and country]",
  email: "[email company and country]",
  backupDays: "[number]", // after how many days old backups are deleted
};

export function LegalPage({ title, version, details, children }: {
  title: string;
  version: string;
  /** What the page mentions of the above: it is a draft while something is missing. */
  details: Record<string, string>;
  children: ReactNode;
}) {
  return (
    <article className="card">
      <h1>{title}</h1>
      <p className="muted">Version {version}</p>
      {Object.values(details).some((value) => value.startsWith("[")) && (
        <p className="message error" role="note">
          This is a draft. The details in [brackets] are still missing.
        </p>
      )}
      {children}
    </article>
  );
}

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return <section className="terms"><h2>{title}</h2>{children}</section>;
}
