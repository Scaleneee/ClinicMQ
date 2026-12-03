from django.contrib import admin

from .models import Medicine

# PrescriptionItem uses a composite primary key, which the Django admin
# does not support, so it is managed through the app's own views instead.


@admin.register(Medicine)
class MedicineAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "unit", "unit_price", "quantity", "reorder_level", "expiry_date", "is_active")
    list_filter = ("category", "is_active")
    search_fields = ("name",)

    def get_queryset(self, request):
        return super().get_queryset(request).with_inventory()

    @admin.display(description="Available", ordering="available_quantity")
    def quantity(self, obj):
        return obj.available_quantity

    @admin.display(description="Earliest expiry", ordering="expiry_date")
    def expiry_date(self, obj):
        return obj.expiry_date
