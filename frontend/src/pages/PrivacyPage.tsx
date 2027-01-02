import { LegalPage, OPERATOR, PROVIDERS, Section } from "./legal";

const VERSION = "2027-01"; // change it together with the text

/** As in RETENTION and REGISTRATION in config/settings.py: a test checks that they are the same. */
const DAYS = {
  INVITATION: 30,
  TIME_OFF: 365,
  CLOSED_BUSINESS: 365,
  ACCOUNT_ACTIVITY: 180,
  BUSINESS_HISTORY: 730,
  CLOSED_COMPLAINT: 365,
};
const SIGN_UP_HOURS = 24;

/**
 * Opens without logging in. Only says what the website really does: update it whenever
 * something new is stored, shown to others or sent to another company.
 */
export function PrivacyPage() {
  return (
    <LegalPage title="Privacy policy" version={VERSION} details={{ ...OPERATOR, ...PROVIDERS }}>
      <Section title="1. Who is responsible">
        <p>
          {OPERATOR.name}, {OPERATOR.address}, runs Booking Marketplace and is responsible for the
          data described here. Write to {OPERATOR.email} with any question about it.
        </p>
        <p>
          A business you book at is itself responsible for what it does with the details of its
          customers.
        </p>
      </Section>

      <Section title="2. In short">
        <ul>
          <li>We use your data to run your account and your bookings, and to keep both safe.</li>
          <li>We do not sell it, show advertising or track you on other websites.</li>
          <li>You can download your data or delete your account yourself, on your profile page.</li>
        </ul>
      </Section>

      <Section title="3. What we store">
        <ul>
          <li>
            <strong>Your account:</strong> name, email address, phone number, language, time zone,
            a photo if you add one, and which terms you accepted and when. Passwords are stored only
            in a form that cannot be read back.
          </li>
          <li>
            <strong>Your bookings:</strong> the business, service, person, time and price, and whether
            the booking was kept or cancelled.
          </li>
          <li><strong>Your reviews:</strong> the stars, the text, and the answer of the business.</li>
          <li>
            <strong>If you report a business:</strong> what you write, and your email address if you are not
            logged in. Only we see it.
          </li>
          <li><strong>If we block you or your business:</strong> the reason.</li>
          <li>
            <strong>If you work for a business:</strong> your role, job title, working hours and time
            off. A reason for time off is optional: please do not write about your health there.
          </li>
          <li>
            <strong>If you run a business:</strong> its contacts, description and services, and the
            company details you send us for the “Verified” badge.
          </li>
          <li>
            <strong>If a business invites you:</strong> the email address it entered, even if you have
            no account.
          </li>
          <li>
            <strong>If you book by phone:</strong> the name and phone number the business enters for
            you, even if you have no account.
          </li>
          <li>
            <strong>Activity:</strong> logins and changes to your account, and important changes in a
            business with the name of the person who made them.
          </li>
          <li>
            <strong>Security:</strong> your IP address, to limit repeated requests and guessing of
            passwords. We save it only in a scrambled form, after a failed login.
          </li>
        </ul>
      </Section>

      <Section title="4. Why we may use it">
        <ul>
          <li>To provide what you signed up for: your account, bookings, and the messages about them.</li>
          <li>
            Because we and our users have a legitimate interest in it: preventing abuse, a history
            that shows a business who changed what, and reviews that help others to choose.
            We may email you once for each business you visit to ask for one. You can turn that off on your
            profile page.
          </li>
          <li>Where the law obliges us to.</li>
        </ul>
        <p>
          We need your name, email address and phone number to open an account. Everything else is up
          to you. No decisions about you are made by a computer alone.
        </p>
      </Section>

      <Section title="5. Who can see it">
        <ul>
          <li>
            <strong>The business you book at</strong> sees your name and your bookings there. It sees
            your phone number until the time of the booking is over, and never your email address.
          </li>
          <li>
            <strong>Everyone</strong> can see the page of a business: its contacts, address and services, and
            the names, photos and job titles of the people who provide them. The services are also in our public list
            of all businesses. Everyone can also see your
            reviews, with your first name. The business sees which booking a review is about.
          </li>
          <li>
            <strong>Your colleagues</strong> see your name, photo, role and job title. The owner and
            admins also see your working hours and your time off with its reason.
          </li>
          <li><strong>Our administrators</strong>, when they help you or check a company.</li>
          <li>
            <strong>Companies that work for us</strong>, only for this purpose: {PROVIDERS.hosting} runs
            our servers, {PROVIDERS.email} delivers our emails, and Twilio (USA) delivers our text
            messages with codes.
          </li>
          <li><strong>Authorities</strong>, if the law obliges us.</li>
        </ul>
        <p>
          Some of these companies may be outside your country. We use them only if the law allows your
          data to be sent there.
        </p>
      </Section>

      <Section title="6. How long we keep it">
        <ul>
          <li><strong>Your account:</strong> until you delete it. A replaced photo is deleted at once.</li>
          <li><strong>An unfinished sign-up:</strong> {SIGN_UP_HOURS} hours.</li>
          <li>
            <strong>Bookings:</strong> as long as you have an account. After that they stay without your
            name and contacts, because the business needs its records. If a business entered the booking
            for you, your phone number is deleted within a day after it, and your name {DAYS.CLOSED_BUSINESS}{" "}
            days after the business closes.
          </li>
          <li>
            <strong>Reviews:</strong> until you delete them, or {DAYS.CLOSED_BUSINESS} days after the business
            closes. If we had checked a review, we keep the fact that there was one, without its content.
            If you delete your account, reviews stay without your name.
          </li>
          <li><strong>Reports about a business:</strong> {DAYS.CLOSED_COMPLAINT} days after we have dealt with them.</li>
          <li><strong>Logins and changes to your account:</strong> {DAYS.ACCOUNT_ACTIVITY} days.</li>
          <li>
            <strong>The history of a business:</strong> {DAYS.BUSINESS_HISTORY} days. It includes the
            email addresses of people who were invited.
          </li>
          <li><strong>Unanswered invitations:</strong> {DAYS.INVITATION} days.</li>
          <li><strong>Time off:</strong> {DAYS.TIME_OFF} days after it ended, or until you leave the business.</li>
          <li>
            <strong>A closed business:</strong> its contacts, team and company details are deleted when
            the owner closes it by deleting their account, and the rest after {DAYS.CLOSED_BUSINESS} days.
          </li>
          <li><strong>Backups:</strong> deleted data can remain in them for up to {PROVIDERS.backupDays} days.</li>
        </ul>
      </Section>

      <Section title="7. Your rights">
        <ul>
          <li><strong>See and take your data:</strong> “Download my data” on your profile page.</li>
          <li><strong>Correct it:</strong> on your profile page.</li>
          <li><strong>Delete it:</strong> “Delete my account” on your profile page.</li>
          <li>
            <strong>Object to how we use it, or ask us to limit that:</strong> write
            to {OPERATOR.email}. You can also do so if you have no account.
          </li>
          <li><strong>Complain</strong> to the data protection authority of the country where you live.</li>
        </ul>
      </Section>

      <Section title="8. What is stored in your browser">
        <p>
          Only what the website needs to work: a key that keeps you logged in, until you log out, and
          the progress of your sign-up, until you close the tab. There are no advertising or
          analytics cookies.
        </p>
      </Section>

      <Section title="9. Changes">
        <p>We update this page when something changes. The version is at the top.</p>
      </Section>
    </LegalPage>
  );
}
