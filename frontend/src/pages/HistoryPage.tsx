import { Link, useParams } from "react-router";
import { EventList } from "../history";
import { vendorsApi } from "../vendorsApi";

/** Who changed what in a business. For the owner and admins. */
export function HistoryPage() {
  const { vendorId = "" } = useParams();
  return (
    <>
      <p><Link to={`/businesses/${vendorId}`}>← Back to the business</Link></p>
      <section className="card">
        <h1>History</h1>
        <p className="muted">Changes to the business and its team in the last two years. Nobody can edit this list.</p>
        <EventList key={vendorId} showActor load={(page) => vendorsApi.history(vendorId, page)} />
      </section>
    </>
  );
}
