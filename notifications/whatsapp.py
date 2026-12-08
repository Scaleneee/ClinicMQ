"""
notifications/whatsapp.py
Send WhatsApp messages through the Twilio WhatsApp Sandbox.

    send_whatsapp(phone, message)   send now and return the WhatsAppLog row (used by the
                                    send_test_whatsapp command)
    queue_whatsapp(phone, message)  send after the current database transaction commits,
                                    in a background thread (used by the queue alerts)

Rules:
- Malaysian numbers are converted to E.164: 012-3456777 -> whatsapp:+60123456777.
- WHATSAPP_ENABLED off: the message is only logged, Twilio is not called.
- A Twilio error never reaches the page: it is caught, logged and saved as "failed".
- Every attempt is saved in WhatsAppLog (sent / failed / skipped).
"""

import logging
import queue
import re
import threading

from django.conf import settings
from django.db import connections, transaction

from .models import WhatsAppLog

logger = logging.getLogger(__name__)


def to_whatsapp_number(phone):
    """012-3456777 / 0123456777 / +60123456777 -> "whatsapp:+60123456777", or None if not a MY mobile."""
    digits = re.sub(r"\D", "", phone or "")
    if digits.startswith("01") and len(digits) in (10, 11):
        digits = "6" + digits                   # 0123456777 -> 60123456777
    if digits.startswith("601") and len(digits) in (11, 12):
        return f"whatsapp:+{digits}"
    return None


def send_whatsapp(phone, message, patient_id=None):
    """Send one WhatsApp message now. Never raises; returns the saved WhatsAppLog."""
    to = to_whatsapp_number(phone)
    sid, error = "", ""

    if to is None:
        status, error = WhatsAppLog.Status.SKIPPED, f"Not a Malaysian mobile number: {phone!r}"
        logger.warning("WhatsApp skipped: %s", error)
    elif not settings.WHATSAPP_ENABLED:
        status = WhatsAppLog.Status.SKIPPED
        logger.info("WhatsApp (not sent, WHATSAPP_ENABLED is off) to %s: %s", to, message)
    elif not (settings.TWILIO_ACCOUNT_SID and settings.TWILIO_AUTH_TOKEN):
        status, error = WhatsAppLog.Status.FAILED, "TWILIO_ACCOUNT_SID or TWILIO_AUTH_TOKEN is not set."
        logger.warning("WhatsApp to %s failed: %s", to, error)
    else:
        try:
            from twilio.rest import Client  # imported here so the rest of ClinicMQ runs without it

            client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
            sent = client.messages.create(from_=settings.TWILIO_WHATSAPP_FROM, to=to, body=message)
            status, sid = WhatsAppLog.Status.SENT, sent.sid or ""
            logger.info("WhatsApp sent to %s (%s)", to, sid)
        except Exception as e:  # Twilio, network or anything else: log it and carry on
            status, error = WhatsAppLog.Status.FAILED, str(e)
            logger.warning("WhatsApp to %s failed: %s", to, error)

    log = WhatsAppLog(patient_id=patient_id, phone=to or (phone or ""), message=message,
                      status=status, twilio_sid=sid, error=error)
    try:
        log.save()
    except Exception:
        logger.exception("Could not save the WhatsAppLog row")
    return log


# ---------------------------------------------------------------------------
# Background sending: one worker thread, so messages go out in the order queued
# ---------------------------------------------------------------------------
_jobs = queue.Queue()
_worker = None
_worker_lock = threading.Lock()


def _work():
    while True:
        phone, message, patient_id = _jobs.get()
        try:
            send_whatsapp(phone, message, patient_id)
        except Exception:
            logger.exception("WhatsApp worker error")
        finally:
            connections.close_all()  # this thread's own DB connection: don't keep a pooler slot
            _jobs.task_done()


def _start_worker():
    global _worker
    with _worker_lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, name="whatsapp-sender", daemon=True)
            _worker.start()


def _dispatch(phone, message, patient_id):
    if settings.WHATSAPP_ASYNC:
        _start_worker()
        _jobs.put((phone, message, patient_id))
    else:
        send_whatsapp(phone, message, patient_id)


def queue_whatsapp(phone, message, patient_id=None):
    """Send after the current transaction commits (nothing is sent if it rolls back)."""
    transaction.on_commit(lambda: _dispatch(phone, message, patient_id))
