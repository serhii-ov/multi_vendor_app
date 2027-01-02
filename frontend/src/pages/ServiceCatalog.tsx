import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { formatDuration, formatPrice } from "../format";
import { ErrorMessage, LoadStatus, useAction, useLoad } from "../ui";
import { vendorsApi, type CatalogCategory } from "../vendorsApi";

/** The services of all businesses, with the categories beside them. Needs no login; booking does. */
export function ServiceCatalog() {
  const [query] = useSearchParams();
  const category = query.get("category") ?? "";
  const { data: categories } = useLoad(vendorsApi.catalogCategories); // without them the list still works
  const all = categories?.flatMap((main) => [main, ...main.subcategories]) ?? [];
  const name = all.find(({ id }) => id === category)?.name;
  return (
    <div className="with-sidebar">
      {categories && categories.length > 0 && <Sidebar categories={categories} chosen={category} />}
      <section className="card">
        <h2>{name ?? (category ? "Services" : "All services")}</h2>
        <ServiceList key={category} category={category} />
      </section>
    </div>
  );
}

function Sidebar({ categories, chosen }: { categories: CatalogCategory[]; chosen: string }) {
  const link = (id: string, name: string, count?: number) => (
    <Link to={id ? `?category=${id}` : "?"} preventScrollReset aria-current={id === chosen ? "true" : undefined}>
      {name}{count !== undefined && <span className="muted"> ({count})</span>}
    </Link>
  );
  return (
    <aside className="card">
      <nav className="categories" aria-label="Categories of services">
        <h2>Categories</h2>
        <ul>
          <li>{link("", "All services")}</li>
          {categories.map((main) => (
            <li key={main.id}>
              {link(main.id, main.name, main.service_count)}
              {main.subcategories.length > 0 && (
                <ul>{main.subcategories.map((sub) => <li key={sub.id}>{link(sub.id, sub.name, sub.service_count)}</li>)}</ul>
              )}
            </li>
          ))}
        </ul>
      </nav>
    </aside>
  );
}

function ServiceList({ category }: { category: string }) {
  const { data, error: loadError, setData, reload } = useLoad(() => vendorsApi.catalog(category, 1));
  const [page, setPage] = useState(1);
  const { pending, error, run } = useAction();
  if (loadError?.status === 404) return <p>This category no longer exists. <Link to="?">Show all services</Link></p>;
  if (!data) return <LoadStatus error={loadError} reload={reload} />;
  if (data.results.length === 0) return <p>There is nothing to book here yet.</p>;

  const more = () => void run(async () => {
    const next = await vendorsApi.catalog(category, page + 1);
    setPage(page + 1);
    setData((all) => all && {
      ...next,
      results: [...all.results, ...next.results.filter(({ id }) => !all.results.some((s) => s.id === id))],
    });
  });

  return (
    <>
      <ul className="list">
        {data.results.map(({ id, name, duration_minutes, price, vendor }) => (
          <li key={id}>
            <div className="item">
              <div className="grow">
                <strong>{name}</strong>
                <p className="muted">
                  {formatDuration(duration_minutes)} · {vendor.name}{" "}
                  {vendor.is_verified && <span className="badge ok">Verified</span>}
                </p>
                {vendor.address && <p className="muted">{vendor.address}</p>}
              </div>
              <strong>{formatPrice(price, vendor.currency)}</strong>
              <Link className="button secondary" to={`/b/${vendor.id}?service=${id}`}
                aria-label={`Free times for ${name} at ${vendor.name}`}>Free times</Link>
            </div>
          </li>
        ))}
      </ul>
      <ErrorMessage error={error} />
      {data.next && (
        <div className="actions">
          <button className="secondary" disabled={pending} onClick={more}>{pending ? "Loading…" : "Show more"}</button>
        </div>
      )}
    </>
  );
}
