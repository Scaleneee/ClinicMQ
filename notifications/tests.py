"""Tests for the WhatsApp queue alerts. Twilio is never called (it is mocked).

    python manage.py test notifications --settings=clinicmq.settings_test
"""

from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings

from notifications.models import WhatsAppLog
from notifications.whatsapp import send_whatsapp, to_whatsapp_number
from queueing import services as q
from queueing.tests import QueueTestCase, at

LIVE = dict(WHATSAPP_ENABLED=True, TWILIO_ACCOUNT_SID="ACtest", TWILIO_AUTH_TOKEN="token")


class PhoneNumberTests(TestCase):
    def test_malaysian_numbers_become_e164(self):
        for raw in ("012-3456777", "0123456777", "012 345 6777", "+60123456777", "60123456777"):
            self.assertEqual(to_whatsapp_number(raw), "whatsapp:+60123456777", raw)
        self.assertEqual(to_whatsapp_number("011-23456789"), "whatsapp:+601123456789")

    def test_not_a_mobile_number(self):
        for raw in ("", None, "03-12345678", "12345"):
            self.assertIsNone(to_whatsapp_number(raw), raw)


class SendWhatsAppTests(TestCase):
    @mock.patch("twilio.rest.Client")
    def test_disabled_only_logs(self, client):
        log = send_whatsapp("012-3456777", "Hello")
        client.assert_not_called()
        self.assertEqual((log.status, log.phone, log.message), ("skipped", "whatsapp:+60123456777", "Hello"))
        self.assertEqual(WhatsAppLog.objects.count(), 1)

    @override_settings(**LIVE)
    @mock.patch("twilio.rest.Client")
    def test_enabled_sends_with_twilio(self, client):
        client.return_value.messages.create.return_value.sid = "SM123"
        log = send_whatsapp("0123456777", "Hello")
        client.return_value.messages.create.assert_called_once_with(
            from_="whatsapp:+14155238886", to="whatsapp:+60123456777", body="Hello")
        self.assertEqual((log.status, log.twilio_sid), ("sent", "SM123"))

    @override_settings(**LIVE)
    @mock.patch("twilio.rest.Client")
    def test_twilio_error_is_logged_not_raised(self, client):
        client.return_value.messages.create.side_effect = Exception("Twilio is down")
        log = send_whatsapp("0123456777", "Hello")
        self.assertEqual((log.status, log.error), ("failed", "Twilio is down"))

    @override_settings(WHATSAPP_ENABLED=True, TWILIO_ACCOUNT_SID="", TWILIO_AUTH_TOKEN="")
    def test_missing_credentials_fail_cleanly(self):
        self.assertEqual(send_whatsapp("0123456777", "Hello").status, "failed")

    def test_bad_number_is_skipped(self):
        log = send_whatsapp("03-12345678", "Hello")
        self.assertEqual(log.status, "skipped")
        self.assertIn("Not a Malaysian mobile number", log.error)


class QueueAlertTests(QueueTestCase):
    """Uses the queue test setup: morning session, Dr. Aisyah Rahman on duty, patients P1, P2..."""

    def walk_in(self, n, minute):
        return q.issue_ticket(issued_by=self.nurse, patient=self.patient(n), source="WALKIN", now=at(9, minute))

    def messages(self, n):
        return list(WhatsAppLog.objects.filter(patient=self.patient(n)).order_by("id")
                    .values_list("message", flat=True))

    def test_issued_near_and_called_alerts(self):
        with self.captureOnCommitCallbacks(execute=True):
            for n in range(1, 6):
                self.walk_in(n, n)

        # 1. Every ticket gets its number and how many are ahead, with the patient's name
        self.assertEqual(self.messages(5)[0],
                         "Hi P5, your ClinicMQ queue number is 005. There are 4 patients ahead of you. "
                         "We will message you when your turn is near.")
        self.assertIn("There is 1 patient ahead of you.", self.messages(2)[0])
        # 2. Turn is near: P1-P4 have 3 or fewer ahead, P5 (4 ahead) not yet
        for n in range(1, 5):
            self.assertIn(f"Hi P{n}, your queue number 00{n} is coming up soon. "
                          "Please make your way to the clinic.", self.messages(n))
        self.assertEqual(len(self.messages(5)), 1)

        with self.captureOnCommitCallbacks(execute=True):
            t = q.call_next(called_by=self.nurse, now=at(9, 20))
        # 3. Called, with the doctor on duty
        self.assertEqual(self.messages(1)[-1],
                         "Hi P1, queue number 001 is now being called. "
                         "Please proceed to the consultation room to see Dr. Aisyah Rahman.")
        # The line moved up: P5 now has 3 ahead
        self.assertIn("coming up soon", self.messages(5)[-1])

        # Never twice for the same ticket
        before = WhatsAppLog.objects.count()
        with self.captureOnCommitCallbacks(execute=True):
            q.call_again(called_by=self.nurse, ticket_id=t.pk, now=at(9, 21))
            q._alert_near_turns(t.queue_date, t.session)
        self.assertEqual(WhatsAppLog.objects.count(), before)
        t.refresh_from_db()
        self.assertTrue(t.called_alert_sent and t.near_alert_sent)

    def test_online_ticket_far_back_gets_near_alert_when_line_moves(self):
        with self.captureOnCommitCallbacks(execute=True):
            for n in range(1, 5):
                self.walk_in(n, n)
            online = self.take(5, now=at(9, 10))
        self.assertEqual(len(self.messages(5)), 1)  # issued only: 4 checked in ahead
        with self.captureOnCommitCallbacks(execute=True):
            q.cancel_ticket(cancelled_by=self.nurse, ticket_id=self.patient(4).queue_tickets.get().pk,
                            now=at(9, 11))
        self.assertIn("Hi P5, your queue number 005 is coming up soon.", self.messages(5)[-1])
        online.refresh_from_db()
        self.assertTrue(online.near_alert_sent)

    def test_nothing_is_sent_if_the_action_fails(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.walk_in(1, 1)
        before = WhatsAppLog.objects.count()
        with self.captureOnCommitCallbacks(execute=True):
            with self.assertRaises(Exception):
                self.walk_in(1, 2)  # already has a number today
        self.assertEqual(WhatsAppLog.objects.count(), before)

    @override_settings(**LIVE)
    @mock.patch("twilio.rest.Client")
    def test_twilio_error_does_not_break_the_queue(self, client):
        client.return_value.messages.create.side_effect = Exception("network down")
        with self.captureOnCommitCallbacks(execute=True):
            t = self.walk_in(1, 1)
        self.assertEqual(t.status, "CHECKED_IN")
        self.assertEqual(set(WhatsAppLog.objects.values_list("status", flat=True)), {"failed"})


class SendTestWhatsAppCommandTests(TestCase):
    def run_command(self, phone):
        out = StringIO()
        call_command("send_test_whatsapp", phone, stdout=out)
        return out.getvalue()

    def test_disabled(self):
        self.assertIn("only logged", self.run_command("0123456777"))
        self.assertEqual(WhatsAppLog.objects.get().message, "ClinicMQ test message")

    @override_settings(**LIVE)
    @mock.patch("twilio.rest.Client")
    def test_sent_and_failed(self, client):
        client.return_value.messages.create.return_value.sid = "SM999"
        self.assertIn("Sent to whatsapp:+60123456777. Twilio SID: SM999", self.run_command("0123456777"))
        client.return_value.messages.create.side_effect = Exception("Unverified number")
        self.assertIn("Failed to send to whatsapp:+60123456777: Unverified number", self.run_command("0123456777"))
