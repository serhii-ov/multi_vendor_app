from datetime import datetime, timedelta
from threading import Barrier, Thread
from unittest.mock import patch

from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditEvent
from bookings.models import Booking
from bookings.tests.test_emails import EmailTestCase
from bookings.tests.test_free_times import KYIV, MONDAY
from reviews.models import Review
from reviews.services import save_review
from users.models import CustomUser
from users.services import delete_account, export_account
from vendors.models import Vendor, VendorMember
from vendors.services import VendorError, export_vendor
from vendors.tests.test_vendors import make_user


@override_settings(COMPANY_REVIEW_EMAIL="check@site.test", FRONTEND_URL="https://site.test")
class ReviewTestCase(EmailTestCase):
    """The booking is on Monday, 10:00-11:00, and it is now Monday, 12:00."""

    def setUp(self):
        super().setUp()
        self.booking = self.booked()
        self.at(MONDAY, "12:00")

    def at(self, day, clock):
        now = datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=KYIV)
        patcher = patch("django.utils.timezone.now", return_value=now)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, rating=4, text="Good cut", user=None, booking=None):
        self.client.force_authenticate(user or self.customer)
        url = reverse("my-review", args=[(booking or self.booking).pk])
        return self.client.put(url, {"rating": rating, "text": text}, format="json")

    def written(self, **kwargs) -> Review:
        res = self.write(**kwargs)
        self.assertEqual(res.status_code, 200, res.data)
        return Review.objects.get(pk=res.data["id"])

    def delete(self, user=None):
        self.client.force_authenticate(user or self.customer)
        return self.client.delete(reverse("my-review", args=[self.booking.pk]))

    def public(self):
        self.client.force_authenticate(None)
        return self.client.get(reverse("public-reviews", args=[self.vendor.pk]))

    def act(self, name, review, user=None, **data):
        """`name`: answer or report."""
        self.client.force_authenticate(user or self.owner)
        return self.client.post(
            reverse(f"review-{name}", args=[self.vendor.pk, review.pk]), data, format="json")

    def decide(self, review, decision, note="", **data):
        """Through the real admin page."""
        root = CustomUser.objects.filter(is_superuser=True).first() or make_user(
            "root", is_staff=True, is_superuser=True)
        self.client.force_authenticate(None)
        self.client.force_login(root)
        review.refresh_from_db()
        url = reverse("admin:reviews_review_change", args=[review.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        res = self.client.post(url, {"decision": decision, "note": note, "seen": review.version, **data})
        self.client.logout()
        return res

    def decided(self, *args):
        self.assertEqual(self.decide(*args).status_code, 302)  # 200 shows the form again, with errors


class WriteTests(ReviewTestCase):
    def test_write_and_change(self):
        emails = self.sent(self.write)
        self.assertEqual(set(emails), {self.owner.email})
        body = emails[self.owner.email].body
        self.assertIn("4 out of 5", body)
        self.assertIn(f"https://site.test/businesses/{self.vendor.pk}/reviews", body)
        self.assertNotIn("Good cut", body)
        self.assertEqual(self.sent(self.write, rating=2), {})
        review = Review.objects.get()
        self.assertEqual((review.rating, review.status), (2, "published"))
        self.assertIsNotNone(review.edited_at)
        for rating in (0, 6, "", None, 2.5):
            self.assertEqual(self.write(rating=rating).status_code, 400, rating)
        self.assertEqual(self.write(text="x" * 2001).status_code, 400)

    def test_business_cannot_prevent_it(self):
        """The booking is still "confirmed" in the tests above: nobody pressed "Completed"."""
        self.at(MONDAY, "10:30")
        for status in ("no_show", "cancelled"):
            with self.subTest(status):
                Booking.objects.update(status="confirmed")
                self.assertEqual(self.set_status(self.booking, status).status_code, 200)
                self.at(MONDAY, "12:00")
                emails = self.sent(self.write)
                self.assertEqual(set(emails), {"check@site.test"})
                self.assertEqual(self.public().data["results"], [])
                Review.objects.all().delete()
                self.at(MONDAY, "10:30")

    def test_when(self):
        self.at(MONDAY, "10:30")
        self.assertRefused(self.write(), "not_reviewable")
        self.set_status(self.booking, "completed")
        self.written()
        self.at("2027-02-03", "10:59")
        self.written(rating=1)
        self.at("2027-02-03", "11:01")
        self.assertRefused(self.write(rating=2), "not_reviewable")
        self.assertEqual(self.delete().status_code, 204)

    def test_cancelled_before_it_began(self):
        self.at(MONDAY, "09:00")
        self.assertEqual(self.cancel(self.booking).status_code, 200)
        self.at(MONDAY, "12:00")
        self.assertRefused(self.write(), "not_reviewable")

    def test_only_the_customer(self):
        for user in (self.owner, self.staff):
            self.assertEqual(self.write(user=user).status_code, 404)
        VendorMember.objects.create(vendor=self.vendor, user=self.customer, role=VendorMember.Role.STAFF)
        self.assertRefused(self.write(), "not_reviewable")
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(reverse("my-reviews")).status_code, 401)

    def test_my_reviews(self):
        self.client.force_authenticate(self.customer)
        url = reverse("my-reviews")
        self.assertEqual(self.client.get(url).data, {"reviews": [], "open": [str(self.booking.pk)]})
        self.written()
        self.client.force_authenticate(self.customer)
        self.assertEqual(self.client.get(url).data["reviews"][0]["booking_id"], str(self.booking.pk))
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get(url).data, {"reviews": [], "open": []})


class PublicTests(ReviewTestCase):
    def test_what_everyone_sees(self):
        self.assertIsNone(self.public().data["average"])
        self.written()
        data = self.public().data
        self.assertEqual((data["count"], data["average"]), (1, 4.0))
        self.assertEqual(set(data["results"][0]), {
            "id", "rating", "text", "created_at", "edited_at", "answer", "answered_at", "author"})
        self.assertEqual(data["results"][0]["author"], self.customer.first_name)
        url = reverse("public-reviews", args=[self.vendor.pk])
        with self.assertNumQueries(4):  # vendor, count, page with authors, average
            self.client.get(url)
        Vendor.objects.filter(pk=self.vendor.pk).update(is_active=False)
        self.assertEqual(self.public().status_code, 404)

    def test_deleted_account(self):
        self.written()
        export = export_account(self.customer)
        self.assertEqual(export["reviews"][0]["text"], "Good cut")
        self.assertEqual(export_vendor(self.vendor, self.owner)["reviews"][0]["rating"], 4)
        delete_account(self.customer)
        self.assertEqual(self.public().data["results"][0]["author"], "")


class AnswerAndReportTests(ReviewTestCase):
    def test_answer_once(self):
        review = self.written()
        emails = self.sent(self.act, "answer", review, answer="Thank you")
        self.assertEqual(set(emails), {self.customer.email})
        self.assertEqual(self.public().data["results"][0]["answer"], "Thank you")
        self.assertRefused(self.act("answer", review, answer="Again"), "already_answered")
        self.assertEqual(self.act("answer", review, answer=" ").status_code, 400)

    def test_who(self):
        review = self.written()
        for user, status in [(self.staff, 403), (self.customer, 404), (self.admin, 200)]:
            self.client.force_authenticate(user)
            self.assertEqual(
                self.client.get(reverse("vendor-reviews", args=[self.vendor.pk])).status_code, status)
            self.assertEqual(self.act("answer", review, user, answer="Hi").status_code, status)
            self.assertEqual(self.act("report", review, user, reason="Insult").status_code, status)
        other = Vendor.objects.create(name="Other")
        VendorMember.objects.create(vendor=other, user=self.owner, role=VendorMember.Role.OWNER)
        self.client.force_authenticate(self.owner)
        url = reverse("review-answer", args=[other.pk, review.pk])
        self.assertEqual(self.client.post(url, {"answer": "Hi"}).status_code, 404)

    def test_reported_review_stays_until_the_decision(self):
        review = self.written()
        emails = self.sent(self.act, "report", review, reason="Insult")
        self.assertIn(f"https://site.test/admin/reviews/review/{review.pk}/change/", emails["check@site.test"].body)
        self.assertEqual(self.public().data["count"], 1)
        self.assertRefused(self.act("report", review, reason="Again"), "already_reported")
        self.assertEqual(self.sent(self.decided, review, "publish"), {})  # nothing has changed
        self.assertRefused(self.act("report", review, reason="Again"), "already_reported")


class DecisionTests(ReviewTestCase):
    def test_remove_and_publish_again(self):
        review = self.written()
        self.assertEqual(self.decide(review, "remove").status_code, 200)  # a reason is missing
        emails = self.sent(self.decided, review, "remove", "Insults a person")
        self.assertEqual(set(emails), {self.customer.email})
        self.assertIn("Reason: Insults a person", emails[self.customer.email].body)
        self.assertEqual(self.public().data["count"], 0)
        self.assertRefused(self.write(rating=1), "removed")
        self.assertRefused(self.delete(), "removed")
        self.assertTrue(AuditEvent.objects.filter(action="review.removed", vendor=self.vendor).exists())
        self.sent(self.decided, review, "publish")
        self.assertEqual(self.public().data["count"], 1)

    def test_changed_after_a_check(self):
        review = self.written()
        self.decided(review, "publish")
        self.assertEqual(set(self.sent(self.write, text="Worse")), {"check@site.test"})
        self.assertEqual(self.public().data["count"], 0)

    def test_changed_while_the_administrator_reads(self):
        review = self.written()
        seen = review.version
        self.at(MONDAY, "12:05")
        self.written(text="Worse")
        self.assertEqual(self.decide(review, "publish", seen=seen).status_code, 200)
        review.refresh_from_db()
        self.assertIsNone(review.checked_at)

    def test_remove_only_the_answer(self):
        review = self.written()
        self.act("answer", review, answer="Idiot")
        emails = self.sent(self.decided, review, "remove_answer", "Insult")
        self.assertEqual(set(emails), {self.owner.email})
        shown = self.public().data["results"][0]
        self.assertEqual((shown["text"], shown["answer"]), ("Good cut", ""))
        self.assertRefused(self.act("answer", review, answer="Again"), "already_answered")
        review.refresh_from_db()
        self.assertEqual(review.note, "")


class SimultaneousTests(TransactionTestCase):
    def test_one_review_for_a_booking(self):
        customer, vendor = make_user("customer"), Vendor.objects.create(name="Salon")
        start = timezone.now() - timedelta(hours=3)
        booking = Booking.objects.create(
            vendor=vendor, customer=customer, provider=make_user("provider"), service_name="Cut", price=1,
            currency="UAH", starts_at=start, ends_at=start + timedelta(hours=1),
            blocked_until=start + timedelta(hours=1))
        barrier, results = Barrier(4), []

        def write(rating):
            try:
                barrier.wait(5)
                results.append(save_review(customer, booking, rating, "").rating)
            except VendorError as error:
                results.append(error.code)
            finally:
                connection.close()

        threads = [Thread(target=write, args=[n]) for n in (1, 2, 3, 4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual((sorted(results), Review.objects.count()), ([1, 2, 3, 4], 1))
