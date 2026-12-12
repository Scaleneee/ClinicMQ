"""Tests for the queue alert emails. Emails stay in memory (locmem backend in settings_test).

    python manage.py test notifications --settings=clinicmq.settings_test
"""

from unittest import mock

from django.core import mail
from django.test import TestCase

from notifications.email_alerts import send_email_alert
from notifications.models import EmailLog
from queueing import services as q
from queueing.tests import QueueTestCase, at


class SendEmailAlertTests(TestCase):
    def test_sends_and_logs(self):
        log = send_email_alert("siti@x.my", "Subject", "Hello")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual((mail.outbox[0].to, mail.outbox[0].subject, mail.outbox[0].body),
                         (["siti@x.my"], "Subject", "Hello"))
        self.assertEqual((log.status, log.email), ("sent", "siti@x.my"))
        self.assertEqual(EmailLog.objects.count(), 1)

    def test_no_email_is_skipped(self):
        log = send_email_alert("", "Subject", "Hello")
        self.assertEqual(mail.outbox, [])
        self.assertEqual(log.status, "skipped")

    @mock.patch("notifications.email_alerts.send_mail", side_effect=OSError("SMTP down"))
    def test_mail_error_is_logged_not_raised(self, _send):
        log = send_email_alert("siti@x.my", "Subject", "Hello")
        self.assertEqual((log.status, log.error), ("failed", "SMTP down"))


class QueueAlertTests(QueueTestCase):
    """Uses the queue test setup: morning session, Dr. Aisyah Rahman on duty, patients P1, P2...
    (each patient logs in as pN@x.my, so the alert goes to that address)."""

    def walk_in(self, n, minute):
        return q.issue_ticket(issued_by=self.nurse, patient=self.patient(n), source="WALKIN", now=at(9, minute))

    def bodies(self, n):
        return [m.body for m in mail.outbox if m.to == [f"p{n}@x.my"]]

    def test_issued_near_and_called_alerts(self):
        with self.captureOnCommitCallbacks(execute=True):
            for n in range(1, 6):
                self.walk_in(n, n)

        # 1. Every ticket gets its number and how many are ahead, with the patient's name
        self.assertEqual(self.bodies(5)[0].splitlines()[0],
                         "Hi P5, your ClinicMQ queue number is 005. There are 4 patients ahead of you. "
                         "We will message you when your turn is near.")
        self.assertIn("There is 1 patient ahead of you.", self.bodies(2)[0])
        self.assertIn("ClinicMQ: your queue number is 005", [m.subject for m in mail.outbox])
        # 2. Turn is near: P1-P4 have 3 or fewer ahead, P5 (4 ahead) not yet
        for n in range(1, 5):
            self.assertIn(f"Hi P{n}, your queue number 00{n} is coming up soon. "
                          "Please make your way to the clinic.", self.bodies(n)[1])
        self.assertEqual(len(self.bodies(5)), 1)

        with self.captureOnCommitCallbacks(execute=True):
            t = q.call_next(called_by=self.nurse, now=at(9, 20))
        # 3. Called, with the doctor on duty
        self.assertEqual(self.bodies(1)[-1].splitlines()[0],
                         "Hi P1, queue number 001 is now being called. "
                         "Please proceed to the consultation room to see Dr. Aisyah Rahman.")
        # The line moved up: P5 now has 3 ahead
        self.assertIn("coming up soon", self.bodies(5)[-1])

        # Never twice for the same ticket
        before = len(mail.outbox)
        with self.captureOnCommitCallbacks(execute=True):
            q.call_again(called_by=self.nurse, ticket_id=t.pk, now=at(9, 21))
            q._alert_near_turns(t.queue_date, t.session)
        self.assertEqual(len(mail.outbox), before)
        t.refresh_from_db()
        self.assertTrue(t.called_alert_sent and t.near_alert_sent)
        self.assertEqual(EmailLog.objects.count(), before)

    def test_online_ticket_far_back_gets_near_alert_when_line_moves(self):
        with self.captureOnCommitCallbacks(execute=True):
            for n in range(1, 5):
                self.walk_in(n, n)
            online = self.take(5, now=at(9, 10))
        self.assertEqual(len(self.bodies(5)), 1)  # issued only: 4 checked in ahead
        with self.captureOnCommitCallbacks(execute=True):
            q.cancel_ticket(cancelled_by=self.nurse, ticket_id=self.patient(4).queue_tickets.get().pk,
                            now=at(9, 11))
        self.assertIn("Hi P5, your queue number 005 is coming up soon.", self.bodies(5)[-1])
        online.refresh_from_db()
        self.assertTrue(online.near_alert_sent)

    def test_near_alert_is_a_styled_email(self):
        with self.captureOnCommitCallbacks(execute=True):
            for n in range(1, 3):
                self.walk_in(n, n)
            online = self.take(3, now=at(9, 10))  # online, not checked in yet
        near = [m for m in mail.outbox if m.to == ["p3@x.my"] and "coming up soon" in m.subject][0]
        html, mime = near.alternatives[0]
        self.assertEqual(mime, "text/html")
        status_url = f"/queue/t/{online.public_token}/"
        for part in ("Your turn is coming up", "Hi P3,", ">003<", "2 patients ahead of you",
                     "Dr. Aisyah Rahman &middot; Morning session", "scanning the QR code at the counter",
                     "View Live Queue", status_url):
            self.assertIn(part, html)
        self.assertNotIn("<style", html)
        # Plain-text version for mail apps without HTML
        for part in ("Hi P3, your queue number 003 is coming up soon.", "2 patients ahead of you.",
                     "Live queue: http", status_url):
            self.assertIn(part, near.body)
        # The log keeps the plain text
        self.assertIn("Hi P3, your queue number 003 is coming up soon.",
                      EmailLog.objects.filter(email="p3@x.my", subject=near.subject).get().message)

    def test_issued_alert_is_a_styled_email(self):
        with self.captureOnCommitCallbacks(execute=True):
            for n in range(1, 5):
                self.walk_in(n, n)
            online = self.take(5, now=at(9, 10))  # online, not checked in yet
        issued = [m for m in mail.outbox if m.to == ["p5@x.my"]][0]
        html, mime = issued.alternatives[0]
        self.assertEqual(mime, "text/html")
        for part in ("You're in the queue", "Hi P5,", ">005<", "4 patients ahead of you",
                     "Dr. Aisyah Rahman &middot; Morning session", "QR code on the waiting-room screen",
                     "View Live Queue", f"/queue/t/{online.public_token}/"):
            self.assertIn(part, html)
        self.assertNotIn("<style", html)
        self.assertIn("Live queue: http", issued.body)
        # A walk-in is checked in at the counter already: no check-in note
        walk_in = [m for m in mail.outbox if m.to == ["p1@x.my"]][0]
        self.assertIn("You're next in line", walk_in.alternatives[0][0])
        self.assertNotIn("QR code", walk_in.alternatives[0][0])

    def test_called_alert_is_a_styled_email(self):
        with self.captureOnCommitCallbacks(execute=True):
            t = self.walk_in(1, 1)
        with self.captureOnCommitCallbacks(execute=True):
            q.call_next(called_by=self.nurse, now=at(9, 20))
        called = [m for m in mail.outbox if "is being called" in m.subject][0]
        html = called.alternatives[0][0]
        for part in ("It's your turn", "Hi P1,", "Now calling", ">001<",
                     "to see Dr. Aisyah Rahman", "within 3 minutes", "marked as missed",
                     f"/queue/t/{t.public_token}/"):
            self.assertIn(part, html)
        self.assertIn("Please come in within 3 minutes", called.body)

    def test_walk_in_near_alert_has_no_check_in_note(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.walk_in(1, 1)  # already checked in at the counter
        near = [m for m in mail.outbox if "coming up soon" in m.subject][0]
        self.assertIn("You're next in line", near.alternatives[0][0])
        self.assertNotIn("scanning the QR code", near.alternatives[0][0])

    def test_login_email_wins_over_record_email(self):
        p = self.patient(1)
        p.email = "old-record@x.my"  # e.g. typed by a nurse before the patient registered online
        p.save()
        with self.captureOnCommitCallbacks(execute=True):
            self.walk_in(1, 1)
        self.assertEqual({tuple(m.to) for m in mail.outbox}, {("p1@x.my",)})

    def test_walk_in_without_account_uses_record_email(self):
        p = self.patient(1)
        p.user, p.email = None, "record@x.my"
        p.save()
        with self.captureOnCommitCallbacks(execute=True):
            self.walk_in(1, 1)
        self.assertEqual({tuple(m.to) for m in mail.outbox}, {("record@x.my",)})

    def test_walk_in_without_email_is_skipped(self):
        p = self.patient(1)
        p.user = None
        p.save()
        with self.captureOnCommitCallbacks(execute=True):
            t = self.walk_in(1, 1)
        self.assertEqual(t.status, "CHECKED_IN")
        self.assertEqual(mail.outbox, [])
        self.assertEqual(set(EmailLog.objects.values_list("status", flat=True)), {"skipped"})

    def test_nothing_is_sent_if_the_action_fails(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.walk_in(1, 1)
        before = len(mail.outbox)
        with self.captureOnCommitCallbacks(execute=True):
            with self.assertRaises(Exception):
                self.walk_in(1, 2)  # already has a number today
        self.assertEqual(len(mail.outbox), before)

    @mock.patch("notifications.email_alerts.send_mail", side_effect=OSError("SMTP down"))
    def test_mail_error_does_not_break_the_queue(self, _send):
        with self.captureOnCommitCallbacks(execute=True):
            t = self.walk_in(1, 1)
        self.assertEqual(t.status, "CHECKED_IN")
        self.assertEqual(set(EmailLog.objects.values_list("status", flat=True)), {"failed"})
