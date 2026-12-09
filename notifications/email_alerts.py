"""
notifications/email_alerts.py
Queue alert emails, sent with Django's send_mail() and the same EMAIL_* settings as the
forgot-password email (Gmail SMTP in .env; printed in the runserver terminal without it).

    send_email_alert(email, subject, message)   send now, return the EmailLog row
    queue_email_alert(email, subject, message)  send after the current database transaction
                                                commits, in a background thread (queue alerts)

Both take an optional html_message: the styled version, with `message` as the plain-text
version for mail apps that don't show HTML.

Rules:
- A mail error never reaches the page: it is caught, logged and saved as "failed".
- No email address: nothing is sent, saved as "skipped".
- Every attempt is saved in EmailLog (sent / failed / skipped).
"""

import logging
import queue
import threading

from django.conf import settings
from django.core.mail import send_mail
from django.db import connections, transaction

from .models import EmailLog

logger = logging.getLogger(__name__)


def send_email_alert(email, subject, message, patient_id=None, html_message=None):
    """Send one alert email now. Never raises; returns the saved EmailLog."""
    email = (email or "").strip()
    error = ""
    if not email:
        status, error = EmailLog.Status.SKIPPED, "The patient has no email address."
        logger.info("Alert email skipped (no email): %s", subject)
    else:
        try:
            send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [email], html_message=html_message)
            status = EmailLog.Status.SENT
            logger.info("Alert email sent to %s: %s", email, subject)
        except Exception as e:  # SMTP, network or anything else: log it and carry on
            status, error = EmailLog.Status.FAILED, str(e)
            logger.warning("Alert email to %s failed: %s", email, error)

    log = EmailLog(patient_id=patient_id, email=email, subject=subject, message=message,
                   status=status, error=error)
    try:
        log.save()
    except Exception:
        logger.exception("Could not save the EmailLog row")
    return log


# ---------------------------------------------------------------------------
# Background sending: one worker thread, so emails go out in the order queued
# ---------------------------------------------------------------------------
_jobs = queue.Queue()
_worker = None
_worker_lock = threading.Lock()


def _work():
    while True:
        args = _jobs.get()
        try:
            send_email_alert(*args)
        except Exception:
            logger.exception("Alert email worker error")
        finally:
            connections.close_all()  # this thread's own DB connection: don't keep a pooler slot
            _jobs.task_done()


def _start_worker():
    global _worker
    with _worker_lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, name="alert-email-sender", daemon=True)
            _worker.start()


def _dispatch(email, subject, message, patient_id, html_message):
    if settings.NOTIFY_ASYNC:
        _start_worker()
        _jobs.put((email, subject, message, patient_id, html_message))
    else:
        send_email_alert(email, subject, message, patient_id, html_message)


def queue_email_alert(email, subject, message, patient_id=None, html_message=None):
    """Send after the current transaction commits (nothing is sent if it rolls back)."""
    transaction.on_commit(lambda: _dispatch(email, subject, message, patient_id, html_message))
