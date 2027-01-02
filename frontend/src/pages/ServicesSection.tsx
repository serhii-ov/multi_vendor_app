import { useState, type SubmitEvent } from "react";
import { Link } from "react-router";
import { formatDuration, formatPrice } from "../format";
import { WITHOUT_CENTS } from "../options";
import { ErrorMessage, Field, LoadStatus, SelectField, text, TextAreaField, useAction, useLoad } from "../ui";
import { vendorsApi, type Category, type Member, type Membership, type Service, type ServiceInput } from "../vendorsApi";

/** What the business offers. The whole team sees it; the owner and admins edit it. */
export function ServicesSection({ me }: { me: Membership }) {
  const vendorId = me.vendor.id;
  const isManager = me.role !== "staff";
  const { data, error, setData, reload } = useLoad(async () => {
    const [services, members, categories] = await Promise.all([
      vendorsApi.services(vendorId), vendorsApi.members(vendorId), vendorsApi.categories(),
    ]);
    return { services, members, categories };
  });
  const [adding, setAdding] = useState(false);

  const change = (update: (services: Service[]) => Service[]) =>
    setData((all) => all && { ...all, services: update(all.services) });

  return (
    <section className="card">
      <h2>Services</h2>
      {!data ? <LoadStatus error={error} reload={reload} /> : (
        <>
          {data.services.length === 0 && <p>There are no services yet.</p>}
          <ul className="list">
            {data.services.map((service) => (
              <ServiceItem key={service.id} me={me} service={service} members={data.members}
                categories={data.categories}
                onChanged={(changed) => change((all) => all.map((s) => (s.id === changed.id ? changed : s)))} />
            ))}
          </ul>
          {isManager && (adding ? (
            <ServiceForm currency={me.vendor.currency} members={data.members} categories={data.categories}
              onCancel={() => setAdding(false)}
              onSave={async (input) => {
                const service = await vendorsApi.createService(vendorId, input);
                change((all) => [...all, service]);
                setAdding(false);
              }} />
          ) : (
            <div className="actions"><button onClick={() => setAdding(true)}>Add a service</button></div>
          ))}
        </>
      )}
    </section>
  );
}

function ServiceItem({ me, service, members, categories, onChanged }: {
  me: Membership;
  service: Service;
  members: Member[];
  categories: Category[];
  onChanged: (service: Service) => void;
}) {
  const { pending, error, run } = useAction();
  const [editing, setEditing] = useState(false);
  const update = async (input: Parameters<typeof vendorsApi.updateService>[2]) =>
    onChanged(await vendorsApi.updateService(me.vendor.id, service.id, input));
  const providers = members.filter(({ id }) => service.provider_ids.includes(id));

  return (
    <li>
      <div className="item">
        <div className="grow">
          <strong>{service.name}</strong>
          <p className="muted">
            {service.category && `${service.category} · `}{formatDuration(service.duration_minutes)}
            {service.break_minutes > 0 && ` + ${formatDuration(service.break_minutes)} break`} · {formatPrice(service.price, me.vendor.currency)}
          </p>
          {service.description && <p className="pre-line">{service.description}</p>}
          <p className="muted">
            {providers.length > 0
              ? `Provided by ${providers.map((m) => m.full_name).join(", ")}`
              : "Nobody provides this service yet"}
          </p>
        </div>
        {service.is_hidden && <span className="badge">Hidden</span>}
      </div>
      {!service.is_hidden && <MissingHours me={me} service={service} members={members} />}
      {me.role !== "staff" && !editing && (
        <div className="actions">
          <button className="secondary" disabled={pending} onClick={() => setEditing(true)}>Edit</button>
          <button className="secondary" disabled={pending}
            onClick={() => void run(() => update({ is_hidden: !service.is_hidden }))}>
            {service.is_hidden ? "Show" : "Hide"}
          </button>
        </div>
      )}
      <ErrorMessage error={error} />
      {editing && (
        <ServiceForm service={service} currency={me.vendor.currency} members={members} categories={categories}
          onCancel={() => setEditing(false)}
          onSave={async (input) => {
            await update(input);
            setEditing(false);
          }} />
      )}
    </li>
  );
}

/** Without working hours there are no free times, and only the person can set their own. */
function MissingHours({ me, service, members }: { me: Membership; service: Service; members: Member[] }) {
  const missing = members.filter(({ id }) => service.providers_without_hours.includes(id));
  const others = missing.filter(({ id }) => id !== me.member_id).map((m) => m.full_name);
  return (
    <>
      {missing.length > others.length && (
        <p className="message error">
          Customers cannot book you yet: you have no working hours.{" "}
          <Link to={`/businesses/${me.vendor.id}/members/${me.member_id}`}>Set them</Link>
        </p>
      )}
      {others.length > 0 && (
        <p className="message error">
          Customers cannot book {others.join(", ")} yet: no working hours are set. Please ask them to
          set their hours under Team → Work time.
        </p>
      )}
    </>
  );
}

/** Creates a service, or edits `service` if it is given. */
function ServiceForm({ service, currency, members, categories, onSave, onCancel }: {
  service?: Service;
  currency: string;
  members: Member[];
  categories: Category[];
  onSave: (input: ServiceInput) => Promise<void>;
  onCancel: () => void;
}) {
  const { pending, error, run } = useAction();
  const errors = error?.fields ?? {};
  const withoutCents = WITHOUT_CENTS.includes(currency);
  // Someone who works alone provides everything.
  const chosen = service?.provider_ids ?? (members.length === 1 ? members.map(({ id }) => id) : []);

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void run(() => onSave({
      name: text(form, "name"),
      description: text(form, "description"),
      category_id: text(form, "category_id") || null,
      duration_minutes: text(form, "duration_minutes"),
      break_minutes: text(form, "break_minutes") || "0",
      price: text(form, "price"),
      provider_ids: form.getAll("provider_ids").map(String),
    }));
  }

  return (
    <form onSubmit={submit}>
      <ErrorMessage error={error} />
      <Field label="Name" name="name" maxLength={150} autoFocus defaultValue={service?.name} error={errors.name} />
      <TextAreaField label="Description (optional)" name="description" maxLength={2000}
        defaultValue={service?.description} error={errors.description} />
      {categories.length > 0 && (
        <SelectField label="Category (optional)" name="category_id" defaultValue={service?.category_id ?? ""}
          error={errors.category_id} options={[
            ["", "No category"],
            ...categories.flatMap(({ id, name, subcategories }): [string, string][] => [
              [id, name], ...subcategories.map((sub): [string, string] => [sub.id, `${name} › ${sub.name}`]),
            ]),
          ]} />
      )}
      <div className="row">
        <Field label="Duration in minutes" name="duration_minutes" type="number" min={5} max={1440}
          defaultValue={service?.duration_minutes} error={errors.duration_minutes} />
        <Field label="Break after it, in minutes (optional)" name="break_minutes" type="number" min={0} max={240}
          required={false} hint="For example for cleaning. Customers do not see it."
          defaultValue={service?.break_minutes || ""} error={errors.break_minutes} />
        <Field label={`Price (${currency})`} name="price" type="number" min={0} max={99999999.99}
          step={withoutCents ? 1 : 0.01} defaultValue={service && (withoutCents ? Number(service.price) : service.price)}
          error={errors.price} />
      </div>
      <fieldset className="day">
        <legend>Who provides it</legend>
        {members.map((member) => (
          <label className="checkbox" key={member.id}>
            <input type="checkbox" name="provider_ids" value={member.id}
              defaultChecked={chosen.includes(member.id)} />
            {member.full_name}{member.is_suspended && " (suspended)"}
          </label>
        ))}
      </fieldset>
      <div className="actions">
        <button disabled={pending}>{pending ? "Saving…" : service ? "Save changes" : "Add service"}</button>
        <button type="button" className="secondary" disabled={pending} onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
