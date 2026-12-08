from django.db import models


class EmailLog(models.Model):
    """One row per queue alert email ClinicMQ tried to send (sent, failed or skipped)."""

    class Status(models.TextChoices):
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        SKIPPED = "skipped", "Skipped"  # the patient has no email address

    patient = models.ForeignKey(
        "patients.Patient", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="email_logs",
    )
    email = models.CharField(max_length=254, blank=True, default="")
    subject = models.CharField(max_length=200)
    message = models.TextField()
    status = models.CharField(max_length=7, choices=Status.choices)
    error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "email log"

    def __str__(self):
        return f"{self.get_status_display()} · {self.email or '(no email)'} · {self.created_at:%d/%m/%Y %H:%M}"
