import { useState, type SubmitEvent } from "react";
import { COUNTRIES, countryName } from "../options";
import { ErrorMessage, Field, LoadStatus, SelectField, text, useAction, useLoad } from "../ui";
import { vendorsApi, type Company, type CompanyInput } from "../vendorsApi";

/** The company behind a business. The owner sends the details, admins can only see them. */
export function CompanySection({ vendorId, isOwner, onSubmitted }: {
  vendorId: string;
  isOwner: boolean;
  onSubmitted: () => void;
}) {
  const { data, error, setData, reload } = useLoad(() => vendorsApi.company(vendorId));
  const [editing, setEditing] = useState(false);

  async function save(input: CompanyInput) {
    setData(await vendorsApi.submitCompany(vendorId, input));
    setEditing(false);
    onSubmitted();
  }

  return (
    <section className="card">
      <h2>Company verification</h2>
      {!data ? <LoadStatus error={error} reload={reload} /> : (
        <>
          <Status company={data} />
          {editing ? <CompanyForm company={data} onSave={save} onCancel={() => setEditing(false)} /> : (
            <>
              {data.status !== "not_submitted" && <Details company={data} />}
              {isOwner && (
                <div className="actions">
                  <button className="secondary" onClick={() => setEditing(true)}>
                    {data.status === "not_submitted" ? "Verify the company…" : "Change the details…"}
                  </button>
                </div>
              )}
            </>
          )}
        </>
      )}
    </section>
  );
}

function Status({ company }: { company: Company }) {
  switch (company.status) {
    case "not_submitted":
      return <p>Tell us which company runs this business. After we have checked it, the business gets a “Verified” badge.</p>;
    case "pending":
      return <p className="message" role="status">We are checking the details. We will email the owner.</p>;
    case "approved":
      return <p><span className="badge ok">Verified</span></p>;
    case "rejected":
      return <p className="message error">We could not verify the company: {company.review_note}</p>;
  }
}

function Details({ company }: { company: Company }) {
  return (
    <>
      <p><strong>{company.legal_name}</strong></p>
      <p className="muted">{company.address}, {countryName(company.country)}</p>
      <p className="muted">
        Registration number: {company.registration_number}
        {company.tax_number && ` · Tax number: ${company.tax_number}`}
      </p>
    </>
  );
}

function CompanyForm({ company, onSave, onCancel }: {
  company: Company;
  onSave: (input: CompanyInput) => Promise<void>;
  onCancel: () => void;
}) {
  const { pending, error, run } = useAction();
  const errors = error?.fields ?? {};

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void run(() => onSave({
      legal_name: text(form, "legal_name"),
      country: text(form, "country"),
      registration_number: text(form, "registration_number"),
      tax_number: text(form, "tax_number"),
      address: text(form, "address"),
    }));
  }

  return (
    <form onSubmit={submit}>
      {company.status === "approved" && (
        <p className="message">The badge disappears until we have checked the new details.</p>
      )}
      <ErrorMessage error={error} />
      <Field label="Legal name" name="legal_name" maxLength={200} autoComplete="organization"
        hint="Exactly as in the company register." defaultValue={company.legal_name} error={errors.legal_name} />
      <SelectField label="Country" name="country" required options={[["", "Choose…"], ...COUNTRIES]}
        defaultValue={company.country} error={errors.country} />
      <div className="row">
        <Field label="Registration number" name="registration_number" maxLength={50}
          defaultValue={company.registration_number} error={errors.registration_number} />
        <Field label="Tax or VAT number (optional)" name="tax_number" maxLength={50} required={false}
          defaultValue={company.tax_number} error={errors.tax_number} />
      </div>
      <Field label="Registered address" name="address" maxLength={300}
        defaultValue={company.address} error={errors.address} />
      <div className="actions">
        <button disabled={pending}>{pending ? "Sending…" : "Send for review"}</button>
        <button type="button" className="secondary" disabled={pending} onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
