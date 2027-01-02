import type { ReactNode } from "react";

/**
 * The version people accept when they sign up. Change it together with the text, here and in
 * TERMS_VERSION in config/settings.py: a test checks that they are the same.
 */
const TERMS_VERSION = "2027-01";

/** Who runs the website. While anything is in [brackets], the page says that it is a draft. */
const OPERATOR = {
  name: "[company name]",
  address: "[registered address]",
  email: "[contact email]",
  country: "[country]", // whose law applies
};
const isDraft = Object.values(OPERATOR).some((value) => value.startsWith("["));

/** Opens without logging in. Only says what the website really does: keep it that way. */
export function TermsPage() {
  return (
    <article className="card">
      <h1>Terms of service</h1>
      <p className="muted">Version {TERMS_VERSION}</p>
      {isDraft && (
        <p className="message error" role="note">
          This is a draft. The details of the company that runs this website are still missing.
        </p>
      )}

      <Section title="1. Who we are">
        <p>
          Booking Marketplace is run by {OPERATOR.name}, {OPERATOR.address}. You can write to us
          at {OPERATOR.email}.
        </p>
        <p>
          On this website independent businesses offer their services, and customers book a time
          with them. By creating an account you accept these terms.
        </p>
      </Section>

      <Section title="2. Your account">
        <ul>
          <li>You must be old enough to enter into a contract where you live.</li>
          <li>Give your real name, and an email address and phone number that are yours.</li>
          <li>Keep your password to yourself. If you think someone else knows it, change it at once.</li>
          <li>One account is enough to book at any business and to work for several.</li>
        </ul>
      </Section>

      <Section title="3. Bookings">
        <ul>
          <li>
            A booking is an agreement between you and the business. The business provides the service
            and is responsible for it; we are not a party to that agreement.
          </li>
          <li>The price is shown before you book, and you pay at the business. We do not take payments.</li>
          <li>A booking keeps its price and duration, even if the business changes the service later.</li>
          <li>
            You can cancel free of charge on this website until the booking begins. Please do so as
            early as you can, so that someone else can have the time.
          </li>
          <li>The business can cancel a booking too. We then email you.</li>
          <li>If you do not come, the business can record that.</li>
        </ul>
      </Section>

      <Section title="4. If you run or work for a business">
        <ul>
          <li>You must be allowed to offer your services, and follow the laws that apply to them.</li>
          <li>Keep your description, prices and working hours correct, and keep the bookings you accept.</li>
          <li>
            Each business has a public page. Anyone can see its contacts and services there, and the
            names, photos and job titles of the people who provide them.
          </li>
          <li>Use the names and phone numbers of customers only for their bookings, not for advertising.</li>
          <li>
            The “Verified” badge means that we have checked the details of the company. It says
            nothing about the quality of its services.
          </li>
          <li>The owner is responsible for the business and decides who is in its team.</li>
        </ul>
      </Section>

      <Section title="5. What is not allowed">
        <ul>
          <li>Pretending to be someone else, or a business that is not yours.</li>
          <li>Making bookings you do not intend to keep.</li>
          <li>Publishing anything illegal, misleading or offensive.</li>
          <li>Trying to get into other people’s accounts, or disturbing how the website works.</li>
        </ul>
        <p>We can block accounts and close businesses that break these rules.</p>
      </Section>

      <Section title="6. Your data">
        <ul>
          <li>The business you book at sees your name, and your phone number until the booking is over.</li>
          <li>You can download the data of your account on your profile page at any time.</li>
        </ul>
      </Section>

      <Section title="7. Deleting your account">
        <ul>
          <li>You can delete your account on your profile page at any time. This cannot be undone.</li>
          <li>Your future bookings are cancelled. Past ones stay with the business, without your name and contacts.</li>
          <li>Businesses you own are closed. To keep one open, transfer its ownership first.</li>
        </ul>
      </Section>

      <Section title="8. Our responsibility">
        <p>
          We do our best to keep the website working, but cannot promise that it is always available
          or free of errors. Nothing in these terms limits the rights that the law gives you as a
          consumer, or our responsibility where the law does not allow it to be limited.
        </p>
      </Section>

      <Section title="9. Changes and law">
        <p>
          We can change these terms. The current version is always on this page. If you do not agree
          with a change, you can delete your account.
        </p>
        <p>
          The law of {OPERATOR.country} applies. If you are a consumer, you also keep the protection
          of the law of the country where you live.
        </p>
      </Section>
    </article>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return <section className="terms"><h2>{title}</h2>{children}</section>;
}
