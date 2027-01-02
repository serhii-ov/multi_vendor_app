import { Link } from "react-router";
import { useAuth } from "../auth";

/** The start page of visitors who are not logged in. Others see their profile there. */
export function HomePage() {
  const { notice } = useAuth();
  return (
    <>
      {notice && <p className="message" role="status">{notice}</p>}
      <section className="card hero">
        <h1>Book a time online, without calling</h1>
        <p>Choose a service, see the times that are really free, and book one in a minute.</p>
        <div className="actions">
          <Link className="button" to="/register">Sign up</Link>
          <Link className="button secondary" to="/login">Log in</Link>
        </div>
      </section>
      <section className="card">
        <h2>For customers</h2>
        <ol className="steps">
          <li><strong>Open the page of the business.</strong> The business gives you its link. You see its services,
            prices, team and reviews without an account.</li>
          <li><strong>Pick a free time.</strong> With a person you choose, or with anyone who is free.</li>
          <li><strong>Log in and book.</strong> You get an email with a file for your calendar, and a reminder the
            day before.</li>
        </ol>
        <p>Plans change: move or cancel your booking online. You pay at the business.</p>
      </section>
      <section className="card">
        <h2>For businesses</h2>
        <ul className="steps">
          <li><strong>Your own public page</strong> with services, prices and the people customers can book.</li>
          <li><strong>No double bookings.</strong> Customers see only times that fit your working hours, breaks and
            time off.</li>
          <li><strong>Your day on one page</strong>, for the whole team or one person, with the bookings you enter
            for people who call.</li>
        </ul>
        <p>Sign up, then open <strong>Businesses</strong> to create yours.</p>
        <div className="actions"><Link className="button secondary" to="/register">Sign up your business</Link></div>
      </section>
    </>
  );
}
