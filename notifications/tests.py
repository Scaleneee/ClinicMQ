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
        self.assertEqual(self.bodies(5)[0],
                         "Hi P5, your ClinicMQ queue number is 005. There are 4 patients ahead of you. "
                         "We will message you when your turn is near.")
        self.assertIn("There is 1 patient ahead of you.", self.bodies(2)[0])
        self.assertIn("ClinicMQ: your queue number is 005", [m.subject for m in mail.outbox])
        # 2. Turn is near: P1-P4 have 3 or fewer ahead, P5 (4 ahead) not yet
        for n in range(1, 5):
            self.assertIn(f"Hi P{n}, your queue number 00{n} is coming up soon. "
                          "Please make your way to the clinic.", self.bodies(n))
        self.assertEqual(len(self.bodies(5)), 1)

        with self.captureOnCommitCallbacks(execute=True):
            t = q.call_next(called_by=self.nurse, now=at(9, 20))
        # 3. Called, with the doctor on duty
        self.assertEqual(self.bodies(1)[-1],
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
