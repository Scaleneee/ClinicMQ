from django.contrib import admin

from .models import EmailLog


@admin.register(EmailLog)
class EmailLogAdmin(admin.ModelAdmin):
    """Read-only: the log is written by notifications/email_alerts.py, never by hand."""

    list_display = ("created_at", "status", "email", "patient", "subject")
    list_filter = ("status", "created_at")
    search_fields = ("email", "subject", "message", "patient__full_name")
    readonly_fields = ("patient", "email", "subject", "message", "status", "error", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
