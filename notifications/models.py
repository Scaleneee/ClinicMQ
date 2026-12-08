from django.db import models


class WhatsAppLog(models.Model):
    """One row per WhatsApp message ClinicMQ tried to send (sent, failed or skipped)."""

    class Status(models.TextChoices):
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        SKIPPED = "skipped", "Skipped"  # WHATSAPP_ENABLED is off, or the phone number is unusable

    patient = models.ForeignKey(
        "patients.Patient", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="whatsapp_logs",
    )  # empty for the send_test_whatsapp command
    phone = models.CharField(max_length=40)        # as sent, e.g. whatsapp:+60123456777
    message = models.TextField()
    status = models.CharField(max_length=7, choices=Status.choices)
    twilio_sid = models.CharField("Twilio message SID", max_length=64, blank=True, default="")
    error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "WhatsApp log"

    def __str__(self):
        return f"{self.get_status_display()} · {self.phone} · {self.created_at:%d/%m/%Y %H:%M}"
