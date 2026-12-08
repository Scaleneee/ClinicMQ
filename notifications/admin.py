from django.contrib import admin

from .models import WhatsAppLog


@admin.register(WhatsAppLog)
class WhatsAppLogAdmin(admin.ModelAdmin):
    """Read-only: the log is written by notifications/whatsapp.py, never by hand."""

    list_display = ("created_at", "status", "phone", "patient", "short_message", "twilio_sid")
    list_filter = ("status", "created_at")
    search_fields = ("phone", "message", "patient__full_name", "twilio_sid")
    readonly_fields = ("patient", "phone", "message", "status", "twilio_sid", "error", "created_at")

    @admin.display(description="Message")
    def short_message(self, obj):
        return obj.message if len(obj.message) <= 60 else obj.message[:57] + "..."

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
