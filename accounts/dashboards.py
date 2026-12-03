"""
accounts/dashboards.py
Staff home pages after login (UI.md §5.2): nurse and admin dashboards.

They only read data from the other modules (queue, medicine, billing); every
change still happens on that module's own pages.
"""

from decimal import Decimal

from django.db.models import DecimalField, ExpressionWrapper, F, Q, Sum
from django.shortcuts import render
from django.utils import timezone

from billing.models import Bill, BillItem
from pharmacy.models import Medicine
from pharmacy.services import soon_date, stock_badges
from queueing import services as q
from queueing.models import QueueTicket

from . import services as acc

def stock_alerts(limit=None):
    today = timezone.localdate()
    meds = Medicine.objects.filter(is_active=True).with_inventory(today).filter(
        Q(available_quantity__lte=F("reorder_level"))
        | Q(available_expiry__lte=soon_date(today))
        | Q(expired_quantity__gt=0)
    )
    priorities = {"Expired": 0, "Out of stock": 1, "Expiring soon": 2, "Low stock": 3}
    for medicine in meds:
        medicine.badges = sorted(stock_badges(medicine, today), key=lambda badge: priorities[badge[0]])
    result = sorted(meds, key=lambda m: (priorities[m.badges[0][0]], m.available_quantity, m.name))
    return result[:limit] if limit else result


def low_stock_count():
    return Medicine.objects.filter(is_active=True).with_inventory().filter(
        available_quantity__lte=F("reorder_level")
    ).count()


def to_dispense_count():
    """Completed visits with medicines not dispensed yet (the same list as the Dispense page)."""
    from pharmacy.services import pending_dispense

    return pending_dispense().count()


def _with_totals(bills):
    """Attach .total_amount (sum of the bill's items) without one query per bill."""
    bills = list(bills.select_related("consultation__ticket__patient").prefetch_related("items"))
    for b in bills:
        b.total_amount = sum((i.quantity * i.unit_price for i in b.items.all()), Decimal("0"))
    return bills


def unpaid_bills(limit=5):
    return _with_totals(Bill.objects.filter(status=Bill.Status.UNPAID).order_by("created_at")[:limit])


def revenue_on(day):
    """Money from bills paid on `day` (void bills don't count)."""
    line = ExpressionWrapper(F("quantity") * F("unit_price"), output_field=DecimalField(max_digits=12, decimal_places=2))
    total = (BillItem.objects.filter(bill__status=Bill.Status.PAID, bill__paid_at__date=day)
             .aggregate(total=Sum(line))["total"])
    return total or Decimal("0")


def _staff_name(user):
    try:
        return user.staff.full_name
    except Exception:  # account without a Staff record (e.g. the superuser)
        return user.get_full_name()


# ---------------------------------------------------------------------------
# Nurse dashboard
# ---------------------------------------------------------------------------
def nurse_dashboard(request):
    q.run_housekeeping()
    o = q.queue_overview()
    today = o["date"]
    todays = QueueTicket.objects.filter(queue_date=today)
    line = list(q.waiting_line(today, o["session"]).select_related("patient")[:8])
    for place, t in enumerate(line, start=1):
        t.place = place

    return render(request, "accounts/dashboard_nurse.html", {
        "name": _staff_name(request.user),
        "o": o,
        "stats": {
            "today": todays.exclude(status__in=[QueueTicket.Status.CANCELLED, QueueTicket.Status.EXPIRED]).count(),
            "checked_in": o["waiting"],
            "to_dispense": to_dispense_count(),
            "low_stock": low_stock_count(),
        },
        "line": line,
        "serving": o["now_serving"],
        "alerts": stock_alerts(limit=5),
        "unpaid": unpaid_bills(limit=5),
    })


# ---------------------------------------------------------------------------
# Admin dashboard
# ---------------------------------------------------------------------------
def admin_dashboard(request):
    q.run_housekeeping()
    today = timezone.localdate()
    seen_today = (QueueTicket.objects.filter(queue_date=today)
                  .exclude(status__in=[QueueTicket.Status.CANCELLED, QueueTicket.Status.EXPIRED]))

    week = acc.week_roster(acc.week_start(today), viewed_by=request.user)
    for day in week:
        day["no_doctor"] = [s for s, shifts in day["sessions"].items()
                            if not day["is_past"] and not any(sh.staff.user.role == "DOCTOR" and sh.staff.user.is_active
                                                              for sh in shifts)]

    return render(request, "accounts/dashboard_admin.html", {
        "name": _staff_name(request.user),
        "stats": {
            "patients_today": seen_today.values("patient_id").distinct().count(),
            "revenue_today": revenue_on(today),
            "revenue_label": f"RM {revenue_on(today):,.2f}",
            "unpaid": Bill.objects.filter(status=Bill.Status.UNPAID).count(),
            "low_stock": low_stock_count(),
        },
        "week": week,
        "recent_bills": _with_totals(Bill.objects.order_by("-created_at")[:8]),
    })


# ---------------------------------------------------------------------------
# Doctor dashboard
# ---------------------------------------------------------------------------
def _avg_minutes(tickets):
    minutes = [(t.completed_at - t.started_at).total_seconds() / 60 for t in tickets
               if t.started_at and t.completed_at and t.completed_at > t.started_at]
    return round(sum(minutes) / len(minutes)) if minutes else None


def doctor_dashboard(request):
    from consultation import services as cs
    from consultation.models import Consultation

    q.run_housekeeping()
    o = q.queue_overview()
    today = o["date"]
    try:
        staff = request.user.staff
    except Exception:  # doctor login without a Staff record
        staff = None

    seen = list(QueueTicket.objects.filter(queue_date=today, status=QueueTicket.Status.COMPLETED, doctor=staff)) \
        if staff else []
    next_shift = acc.upcoming_shifts(staff, limit=1).first() if staff else None
    recent = (Consultation.objects.filter(doctor=staff).select_related("ticket__patient")
              .prefetch_related("medical_certificate").order_by("-created_at")[:8]) if staff else []

    return render(request, "accounts/dashboard_doctor.html", {
        "name": staff.full_name if staff else request.user.get_full_name(),
        "o": o,
        "on_duty": staff is not None and o["doctor"] is not None and o["doctor"].pk == staff.pk,
        "stats": {
            "waiting": o["waiting"],
            "seen": len(seen),
            "avg": _avg_minutes(seen),
            "next_shift": next_shift,
        },
        "needs_notes": cs.visits_without_notes(doctor_user=request.user),
        "recent": recent,
    })
