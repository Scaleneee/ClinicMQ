from django.conf import settings
from django.core.management.base import BaseCommand

from notifications.models import WhatsAppLog
from notifications.whatsapp import send_whatsapp


class Command(BaseCommand):
    help = 'Send "ClinicMQ test message" to a phone, e.g. python manage.py send_test_whatsapp 0123456777'

    def add_arguments(self, parser):
        parser.add_argument("phone", help="Malaysian mobile number, e.g. 0123456777 or 012-3456777")

    def handle(self, *args, **options):
        log = send_whatsapp(options["phone"], "ClinicMQ test message")
        if log.status == WhatsAppLog.Status.SENT:
            self.stdout.write(self.style.SUCCESS(f"Sent to {log.phone}. Twilio SID: {log.twilio_sid}"))
        elif log.status == WhatsAppLog.Status.FAILED:
            self.stdout.write(self.style.ERROR(f"Failed to send to {log.phone}: {log.error}"))
        elif log.error:
            self.stdout.write(self.style.WARNING(f"Skipped: {log.error}"))
        else:
            self.stdout.write(self.style.WARNING(
                f"Skipped: WHATSAPP_ENABLED is {settings.WHATSAPP_ENABLED}, so the message to "
                f"{log.phone} was only logged. Set WHATSAPP_ENABLED=True in .env to really send it."
            ))
