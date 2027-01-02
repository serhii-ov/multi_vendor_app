import { useEffect, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { formatDuration, formatPrice } from "../format";
import { reviewsApi } from "../reviewsApi";
import { LoadStatus, useLoad } from "../ui";
import { vendorsApi, type PublicVendor } from "../vendorsApi";
import { FreeTimes } from "./FreeTimes";
import { ReportBusiness } from "./ReportBusiness";
import { ReviewPages, ReviewText } from "./Reviews";

/** What customers see of a business. Opens by a direct link, without logging in. */
export function PublicPage() {
  const { vendorId = "" } = useParams();
  return <PublicBusiness key={vendorId} vendorId={vendorId} />;
}

function PublicBusiness({ vendorId }: { vendorId: string }) {
  const { data: vendor, error, reload } = useLoad(() => vendorsApi.publicPage(vendorId));

  useEffect(() => {
    if (!vendor) return;
    const before = document.title;
    document.title = vendor.name;
    return () => { document.title = before; };
  }, [vendor]);

  if (error?.status === 404) {
    return (
      <section className="card">
        <h1>Business not found</h1>
        <p>The link may be wrong, or the business has closed.</p>
      </section>
    );
  }
  if (!vendor) return <section className="card"><LoadStatus error={error} reload={reload} /></section>;
  return (
    <>
      <section className="card">
        <h1>{vendor.name} {vendor.is_verified && <span className="badge ok">Verified</span>}</h1>
        {vendor.description && <p className="pre-line">{vendor.description}</p>}
        {vendor.address && <p className="pre-line">Address: {vendor.address}</p>}
        {vendor.phone_number && <p>Phone: <a href={`tel:${vendor.phone_number}`}>{vendor.phone_number}</a></p>}
        {vendor.email && <p className="pre-line">Email: <a href={`mailto:${vendor.email}`}>{vendor.email}</a></p>}
      </section>
      <ServiceList vendor={vendor} />
      {vendor.staff.length > 0 && <StaffList staff={vendor.staff} />}
      <ReviewList vendorId={vendor.id} />
      <ReportBusiness vendorId={vendor.id} />
    </>
  );
}

function ReviewList({ vendorId }: { vendorId: string }) {
  return (
    <section className="card">
      <h2>Reviews</h2>
      <ReviewPages load={(page) => reviewsApi.ofBusiness(vendorId, page)} empty={<p>There are no reviews yet.</p>}>
        {(review) => <ReviewText review={review} by={review.author || "Deleted user"} />}
      </ReviewPages>
      <p className="muted">
        Only customers who booked here on this website can write a review.{" "}
        <Link to="/terms">How we handle reviews</Link>
      </p>
    </section>
  );
}

type PublicService = PublicVendor["services"][number];

function ServiceList({ vendor }: { vendor: PublicVendor }) {
  return (
    <section className="card">
      <h2>Services</h2>
      {vendor.services.length === 0 && <p>There are no services yet.</p>}
      {byCategory(vendor.services).map(([category, services], _, groups) => (
        <div key={category}>
          {groups.length > 1 && <h3>{category || "Other services"}</h3>}
          <ul className="list">
            {services.map((service) => <ServiceItem key={service.id} vendor={vendor} service={service} />)}
          </ul>
        </div>
      ))}
    </section>
  );
}

/** In alphabetical order, and those without a category last. */
function byCategory(services: PublicService[]): [string, PublicService[]][] {
  const groups = new Map<string, PublicService[]>();
  for (const service of services) {
    const category = service.category ?? "";
    groups.set(category, [...(groups.get(category) ?? []), service]);
  }
  return [...groups].sort(([a], [b]) => Number(!a) - Number(!b) || a.localeCompare(b));
}

function ServiceItem({ vendor, service }: { vendor: PublicVendor; service: PublicService }) {
  const [query] = useSearchParams();
  const chosen = query.get("service") === service.id; // in the list of all businesses
  const [open, setOpen] = useState(chosen);
  const item = useRef<HTMLLIElement>(null);
  useEffect(() => { if (chosen) item.current?.scrollIntoView(); }, [chosen]);
  const providers = vendor.staff.filter(({ id }) => service.provider_ids.includes(id));
  return (
    <li ref={item}>
      <div className="item">
        <div className="grow">
          <strong>{service.name}</strong>
          <p className="muted">
            {formatDuration(service.duration_minutes)}
            {providers.length > 0 && ` · with ${providers.map((p) => p.full_name).join(", ")}`}
          </p>
          {service.description && <p className="pre-line">{service.description}</p>}
        </div>
        <strong>{formatPrice(service.price, vendor.currency)}</strong>
      </div>
      {providers.length > 0 && (
        <div className="actions">
          <button className="secondary" aria-expanded={open} aria-label={`Free times for ${service.name}`}
            onClick={() => setOpen(!open)}>
            {open ? "Hide free times" : "Free times"}
          </button>
        </div>
      )}
      {open && providers.length > 0 && <FreeTimes vendor={vendor} service={service} providers={providers} />}
    </li>
  );
}

function StaffList({ staff }: Pick<PublicVendor, "staff">) {
  return (
    <section className="card">
      <h2>Team</h2>
      <ul className="list">
        {staff.map((person) => (
          <li key={person.id}>
            <div className="item">
              {person.avatar
                ? <img className="avatar small" src={person.avatar} alt="" />
                : <div className="avatar small" aria-hidden="true">{person.full_name.slice(0, 1)}</div>}
              <div className="grow">
                <strong>{person.full_name}</strong>
                {person.job_title && <p className="muted">{person.job_title}</p>}
              </div>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
