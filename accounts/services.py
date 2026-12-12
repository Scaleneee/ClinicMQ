"""
accounts/services.py
Business logic for the Staff & Schedule module. Views call these functions; keep views thin.

Rules (DESC.md, Module 3):
  - Only admins add, edit, deactivate and reactivate staff, and manage shifts
  - Email is unique; it is also the username (everyone logs in with email)
  - Role is DOCTOR, NURSE or ADMIN
  - Deactivated staff cannot log in; an admin can't deactivate themself or the last admin
  - Only one doctor per session; a staff member works a session only once
  - Shifts are for today onwards; past shifts are kept as read-only history

Errors: ValidationError (message for the user) and PermissionDenied (wrong role).
"""

import datetime as dt
import re

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from patients.services import PHONE_PATTERN, normalize_phone

from .models import Session, Shift, Staff

User = get_user_model()

STAFF_ROLES = {"DOCTOR", "NURSE", "ADMIN"}


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def _require_admin(user, message="Only admins can manage staff and schedules."):
    if not user.is_authenticated or user.role != "ADMIN":
        raise PermissionDenied(message)


def _require_staff(user):
    if not user.is_authenticated or user.role not in STAFF_ROLES:
        raise PermissionDenied("Only clinic staff can view this.")


def _clean_name(raw):
    return " ".join((raw or "").split())


def display_name(staff):
    """'Dr. Aisyah Rahman' for doctors, otherwise the full name."""
    return f"Dr. {staff.full_name}" if staff.user.role == User.Role.DOCTOR else staff.full_name


# ---------------------------------------------------------------------------
# Who is on duty (used by the queue)
# ---------------------------------------------------------------------------
def staff_on_duty(date, session, role=None):
    """Active staff with a shift on `date` for `session` ("MORNING" / "NIGHT").

    Deactivated staff (their login is disabled) are left out.
    Optionally filter by role ("DOCTOR", "NURSE", "ADMIN").
    """
    staff = Staff.objects.filter(
        user__is_active=True,
        shifts__shift_date=date,
        shifts__session=session,
    )
    if role:
        staff = staff.filter(user__role=role)
    return staff.select_related("user").order_by("full_name").distinct()


def doctor_on_duty(date, session):
    """The doctor working this session, or None (no doctor means no queue numbers).

    The clinic has one doctor per session; if two were rostered by mistake,
    the first by name is returned.
    """
    return staff_on_duty(date, session, role=User.Role.DOCTOR).first()


# ---------------------------------------------------------------------------
# Retrieve: staff list
# ---------------------------------------------------------------------------

def list_staff(*, viewed_by, role=None, query=""):
    """Staff for the list page: optional role filter and search by name, email or role."""
    _require_staff(viewed_by)
    staff = Staff.objects.select_related("user")

    if role in STAFF_ROLES:
        staff = staff.filter(user__role=role)
    query = (query or "").strip()

    if query:
        search_filter = (
            Q(full_name__icontains=query)
            | Q(user__email__icontains=query)
            | Q(user__role__iexact=query)
        )
        if query.lower().startswith(("dr. ", "dr ")):
            doctor_name = query.split(" ", 1)[1].strip()

            if doctor_name:
                search_filter |= Q(
                    user__role="DOCTOR",
                    full_name__icontains=doctor_name
                )
        staff = staff.filter(search_filter)

    return staff.order_by("-user__is_active", "user__role", "full_name")


# ---------------------------------------------------------------------------
# Create / update staff (admin)
# ---------------------------------------------------------------------------

def _validate_staff_fields(
    *, full_name, email, role, phone, exclude_user_id=None
):
    raw_name = (full_name or "").strip()
    full_name = _clean_name(raw_name)
    email = (email or "").strip().lower()
    role = (role or "").strip().upper()
    raw_phone = (phone or "").strip()
    errors = {}

    # Full name validation
    if not raw_name:
        errors["full_name"] = (
            "Please enter the staff member's full name."
        )
    elif len(raw_name) > 100:
        errors["full_name"] = (
            "Full name must not exceed 100 characters."
        )
    elif not re.fullmatch(r"[A-Za-z ]+", raw_name):
        errors["full_name"] = (
            "Full name must contain English letters and spaces only."
        )

    # Email validation
    if not email:
        errors["email"] = "Please enter an email address."
    elif len(email) > 254:
        errors["email"] = (
            "Email address must not exceed 254 characters."
        )
    else:
        try:
            validate_email(email)
        except ValidationError:
            errors["email"] = (
                "Please enter a valid email address "
                "(e.g. name@example.com)."
            )
        else:
            taken = User.objects.filter(
                Q(email__iexact=email) |
                Q(username__iexact=email)
            )

            if exclude_user_id:
                taken = taken.exclude(pk=exclude_user_id)

            if taken.exists():
                errors["email"] = (
                    "This email address is already registered. "
                    "Please use a different email address."
                )

    # Role validation
    if not role:
        errors["role"] = "Please select a staff role."
    elif role not in STAFF_ROLES:
        errors["role"] = "Please select a valid staff role."

    # Phone validation
    if not raw_phone:
        errors["phone"] = "Please enter a phone number."
    elif not re.fullmatch(r"[0-9-]+", raw_phone):
        errors["phone"] = (
            "Phone number must contain digits "
            "and an optional dash only."
        )
    elif not re.fullmatch(
        r"01[0-9]{8,9}", raw_phone.replace("-", "")
    ):
        errors["phone"] = (
            "Phone number must contain 10 or 11 digits "
            "and start with 01."
        )
    elif not re.fullmatch(
        r"01[0-9]-?[0-9]{7,8}", raw_phone
    ):
        errors["phone"] = (
            "Please enter a valid phone number "
            "(e.g. 012-3456789)."
        )

    phone = (
        normalize_phone(raw_phone)
        if "phone" not in errors
        else raw_phone
    )

    return errors, {
        "full_name": full_name,
        "email": email,
        "role": role,
        "phone": phone,
    }



@transaction.atomic
def create_staff(*, created_by, full_name, email, role, phone, password, specialty=None) -> Staff:
    """Add a doctor, nurse or admin: a login account (email = username) plus its Staff record."""
    _require_admin(created_by)
    errors, data = _validate_staff_fields(full_name=full_name, email=email, role=role, phone=phone)
    
    try:
        validate_password(
            password,
            user=User(
                email=data["email"],
                username=data["email"],
            ),
        )
    except ValidationError as e:
        password_messages = {
            "password_too_short":
                "Password must contain at least 8 characters.",

            "password_too_common":
                "This password is too common. "
                "Please choose a different password.",

            "password_entirely_numeric":
                "Password must not contain only numbers.",

            "password_too_similar":
                "Password must not be too similar "
                "to personal information.",
        }

        errors["password"] = [
            password_messages.get(
                error.code,
                error.messages[0],
            )
            for error in e.error_list
        ]

    if errors:
        raise ValidationError(errors)

    specialty = (specialty or "").strip() or None
    try:
        user = User.objects.create_user(
            username=data["email"], email=data["email"], password=password, role=data["role"],
        )
    except IntegrityError:
        raise ValidationError({"email": "This email address is already registered. Please use a different email address."})
    return Staff.objects.create(
        user=user,
        full_name=data["full_name"],
        phone=data["phone"],
        specialty=specialty if data["role"] == User.Role.DOCTOR else None,
    )


@transaction.atomic
def update_staff(*, updated_by, staff_id, full_name, email, role, phone, specialty=None) -> Staff:
    """Edit details or role. The login account (email, username, role) changes with it."""
    _require_admin(updated_by)
    staff = _get_staff_for_update(staff_id)
    errors, data = _validate_staff_fields(full_name=full_name, email=email, role=role, phone=phone,
                                          exclude_user_id=staff.user_id)

    
    if not errors.get("role") and data["role"] != staff.user.role:
        if staff.user.role == User.Role.ADMIN and staff.user.is_active and _active_admin_count() <= 1:
            errors["role"] = "This is the only active admin, so the role can't be changed."
        elif staff.user_id == updated_by.id:
            errors["role"] = "You can't change your own role."
        elif data["role"] == User.Role.DOCTOR:
            clash = _doctor_clashes(staff)
            if clash:
                errors["role"] = clash

        # Prevent role changes if the staff member has current or upcoming shifts.
        if not errors.get("role"):
            from queueing.services import session_end

            now = timezone.localtime()

            shifts = staff.shifts.filter(
                shift_date__gte=now.date()
            )

            for shift in shifts:
                if session_end(shift.shift_date, shift.session) > now:
                    errors["role"] = (
                        "This staff member has current or upcoming shifts. "
                        "Please reassign or remove these shifts before changing the role."
                    )
                    break

    if errors:
        raise ValidationError(errors)


    staff.full_name = data["full_name"]
    staff.phone = data["phone"]
    staff.specialty = ((specialty or "").strip() or None) if data["role"] == User.Role.DOCTOR else None
    staff.save()

    user = staff.user  # the role is saved on the login account
    user.email = data["email"]
    user.username = data["email"]
    user.role = data["role"]
    try:
        user.save(update_fields=["email", "username", "role"])
    except IntegrityError:
        raise ValidationError({"email": "An account with this email already exists."})
    return staff


# ---------------------------------------------------------------------------
# Delete: deactivate / reactivate (admin)
# ---------------------------------------------------------------------------
def _get_staff_for_update(staff_id):
    try:
        return Staff.objects.select_for_update().select_related("user").get(pk=staff_id)
    except Staff.DoesNotExist:
        raise ValidationError("Staff member not found.")


def _active_admin_count():
    return User.objects.filter(role=User.Role.ADMIN, is_active=True).count()



@transaction.atomic
def deactivate_staff(*, deactivated_by, staff_id) -> Staff:
    """Deactivate a staff account without current or upcoming shifts."""
    from queueing.services import session_end

    _require_admin(deactivated_by)
    staff = _get_staff_for_update(staff_id)

    if not staff.user.is_active:
        raise ValidationError(f"{staff.full_name} is already deactivated.")

    if staff.user_id == deactivated_by.id:
        raise ValidationError("You can't deactivate your own account.")

    if staff.user.role == User.Role.ADMIN and _active_admin_count() <= 1:
        raise ValidationError("This is the only active admin, so it can't be deactivated.")

    # Prevent deactivation if the staff member has current or upcoming shifts.
    now = timezone.localtime()

    shifts = staff.shifts.filter(
        shift_date__gte=now.date()
    )

    for shift in shifts:
        if session_end(shift.shift_date, shift.session) > now:
            raise ValidationError(
                "This staff member has current or upcoming shifts. "
                "Please reassign or remove these shifts before deactivating the account."
            )

    staff.user.is_active = False
    staff.user.save(update_fields=["is_active"])
    return staff



@transaction.atomic
def reactivate_staff(*, reactivated_by, staff_id) -> Staff:
    """Let a deactivated staff member log in and work again."""
    _require_admin(reactivated_by)
    staff = _get_staff_for_update(staff_id)
    if staff.user.is_active:
        raise ValidationError(f"{staff.full_name} is already active.")
    if staff.user.role == User.Role.DOCTOR:
        clash = _doctor_clashes(staff)
        if clash:
            raise ValidationError(clash)

    staff.user.is_active = True
    staff.user.save(update_fields=["is_active"])
    return staff


def _doctor_clashes(staff):
    """If `staff` became/returned as a doctor, would any upcoming shift have two doctors?"""
    today = timezone.localdate()
    for shift in staff.shifts.filter(shift_date__gte=today).order_by("shift_date", "session"):
        other = doctor_on_duty(shift.shift_date, shift.session)
        if other and other.pk != staff.pk:
            return (f"{display_name(other)} is already on duty on {shift.shift_date:%d %b %Y} "
                    f"({shift.get_session_display().lower()}). Remove one of the shifts first.")
    return None


# ---------------------------------------------------------------------------
# Schedule: weekly roster
# ---------------------------------------------------------------------------
def week_start(day=None):
    """Monday of the week containing `day` (default today)."""
    day = day or timezone.localdate()
    return day - dt.timedelta(days=day.weekday())


def week_roster(start, *, viewed_by):
    """7 days × Morning/Night for the week starting on Monday `start`.

    Returns a list of days: {"date", "is_today", "is_past", "sessions": {"MORNING": [shift…], "NIGHT": [...]}}
    Each shift has .staff loaded; doctors are listed first.
    """
    _require_staff(viewed_by)
    days = [start + dt.timedelta(days=i) for i in range(7)]
    shifts = (
        Shift.objects.filter(shift_date__range=(days[0], days[-1]))
        .select_related("staff", "staff__user")
        .order_by("shift_date", "session", "staff__user__role", "staff__full_name")
    )
    today = timezone.localdate()
    roster = [{"date": d, "is_today": d == today, "is_past": d < today,
               "sessions": {Session.MORNING: [], Session.NIGHT: []}} for d in days]
    by_date = {r["date"]: r for r in roster}
    for shift in shifts:
        by_date[shift.shift_date]["sessions"][shift.session].append(shift)
    for r in roster:  # doctors first, then nurses, then admins
        for session in r["sessions"]:
            r["sessions"][session].sort(key=lambda s: (["DOCTOR", "NURSE", "ADMIN"].index(s.staff.user.role),
                                                       s.staff.full_name))
    return roster


def upcoming_shifts(staff, limit=5):
    return staff.shifts.filter(shift_date__gte=timezone.localdate()).order_by("shift_date", "session")[:limit]


# ---------------------------------------------------------------------------
# Schedule: add / edit / remove shifts (admin)
# ---------------------------------------------------------------------------
def _check_shift(*, staff, shift_date, session, exclude_shift_id=None):
    """Field errors for a shift, or {}."""
    from queueing.services import session_end
    errors = {}
    now = timezone.localtime()
    today = now.date()
    if session not in (Session.MORNING, Session.NIGHT):
        errors["session"] = "Session must be Morning or Night."
    if shift_date is None:
        errors["shift_date"] = "Date is required."
    elif shift_date < today:
        errors["shift_date"] = "Shifts can only be added for today or later."
    elif session in (Session.MORNING, Session.NIGHT):
        if session_end(shift_date, session) <= now:
            errors["session"] = (
                "Cannot assign a shift to a session that has already ended."
            )
    if staff is not None and not staff.user.is_active:
        errors["staff"] = f"{staff.full_name} is deactivated. Reactivate them first."
    if errors or staff is None:
        return errors

    same = Shift.objects.filter(staff=staff, shift_date=shift_date, session=session)
    if exclude_shift_id:
        same = same.exclude(pk=exclude_shift_id)
    if same.exists():
        errors["staff"] = f"{display_name(staff)} already works this session."
    elif staff.user.role == User.Role.DOCTOR:
        others = (Shift.objects.filter(shift_date=shift_date, session=session, staff__user__role=User.Role.DOCTOR,
                                       staff__user__is_active=True)
                  .exclude(staff=staff).select_related("staff"))
        if exclude_shift_id:
            others = others.exclude(pk=exclude_shift_id)
        other = others.first()
        if other:  # one room, one doctor
            errors["staff"] = f"{display_name(other.staff)} is already on duty for this session."
    return errors


def _get_staff(staff_id):
    try:
        return Staff.objects.select_related("user").get(pk=staff_id)
    except (Staff.DoesNotExist, ValueError, TypeError):
        return None


@transaction.atomic
def add_shift(*, added_by, staff_id, shift_date, session) -> Shift:
    _require_admin(added_by)
    staff = _get_staff(staff_id)
    errors = {} if staff else {"staff": "Choose a staff member."}
    errors.update(_check_shift(staff=staff, shift_date=shift_date, session=session))
    if errors:
        raise ValidationError(errors)
    try:
        return Shift.objects.create(staff=staff, shift_date=shift_date, session=session)
    except IntegrityError:
        raise ValidationError({"staff": f"{display_name(staff)} already works this session."})


@transaction.atomic
def update_shift(*, updated_by, shift_id, staff_id, shift_date, session) -> Shift:
    _require_admin(updated_by)
    shift = _get_shift_for_update(shift_id)
    staff = _get_staff(staff_id)
    errors = {} if staff else {"staff": "Choose a staff member."}
    errors.update(_check_shift(staff=staff, shift_date=shift_date, session=session, exclude_shift_id=shift.pk))
    if errors:
        raise ValidationError(errors)
    shift.staff, shift.shift_date, shift.session = staff, shift_date, session
    try:
        shift.save()
    except IntegrityError:
        raise ValidationError({"staff": f"{display_name(staff)} already works this session."})
    return shift


@transaction.atomic
def remove_shift(*, removed_by, shift_id) -> None:
    _require_admin(removed_by)
    shift = _get_shift_for_update(shift_id)
    shift.delete()


def _get_shift_for_update(shift_id):
    from queueing.services import session_end
    try:
        shift = Shift.objects.select_for_update().get(pk=shift_id)
    except Shift.DoesNotExist:
        raise ValidationError("Shift not found.")
    if session_end(shift.shift_date, shift.session) <= timezone.localtime():
        raise ValidationError(
            "Shifts from completed sessions cannot be changed or removed.")
    return shift

# ---------------------------------------------------------------------------
# My Profile (Admin)
# ---------------------------------------------------------------------------
@transaction.atomic
def update_admin_profile(*, updated_by, phone, email) -> Staff:
    _require_admin(updated_by)

    staff = Staff.objects.select_for_update().select_related("user").get(
        user=updated_by
    )

    errors, data = _validate_staff_fields(
        full_name=staff.full_name,
        email=email,
        role=staff.user.role,
        phone=phone,
        exclude_user_id=staff.user_id,
    )

    errors = {
        field: message
        for field, message in errors.items()
        if field in ("phone", "email")
    }

    if errors:
        raise ValidationError(errors)
    staff.phone = data["phone"]
    staff.save(update_fields=["phone"])
    user = staff.user
    user.email = data["email"]
    user.username = data["email"]

    try:
        user.save(update_fields=["email", "username"])
    except IntegrityError:
        raise ValidationError({
            "email": "This email address is already registered. "
                     "Please use a different email address."
        })

    return staff