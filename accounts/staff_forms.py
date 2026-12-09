"""Forms for the Staff & Schedule screens. Formats are checked here; the rules
(unique email, one doctor per session, ...) are checked by accounts/services.py."""

from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.password_validation import (
    MinimumLengthValidator,
    NumericPasswordValidator,
    validate_password,
)

import re
from django.utils.safestring import mark_safe
from django import forms
from django.core.exceptions import ValidationError
from .models import Session

ROLE_CHOICES = [("", "Select"), ("DOCTOR", "Doctor"), ("NURSE", "Nurse"), ("ADMIN", "Admin")]



class StaffForm(forms.Form):
    full_name = forms.CharField(
        label="Full name",
        max_length=100,
        error_messages={
            "required": "Please enter the staff member's full name.",
            "max_length": "Full name must not exceed 100 characters.",
        },
    )


    email = forms.EmailField(
        label="Email",
        max_length=254,
        widget=forms.EmailInput(attrs={
            "placeholder": "name@example.com",
        }),
        error_messages={
            "required": "Please enter an email address.",
            "invalid": "Please enter a valid email address (e.g. name@example.com).",
            "max_length": "Email address must not exceed 254 characters.",
        },
    )


    role = forms.ChoiceField(
        label="Role",
        choices=ROLE_CHOICES,
        error_messages={
            "required": "Please select a staff role.",
            "invalid_choice": "Please select a valid staff role.",
        },
    )

    phone = forms.CharField(
        label="Phone",
        max_length=20,
        help_text="",
        widget=forms.TextInput(attrs={
            "placeholder": "012-3456789",
            "inputmode": "tel",
        }),
        error_messages={
            "required": "Please enter a phone number.",
            "max_length": "Please enter a valid phone number.",
        },
    )

    specialty = forms.CharField(
        label="Specialty",
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={
            "placeholder": "e.g. General Practice",
        }),
        error_messages={
            "max_length": "Specialty must not exceed 100 characters.",
        },
    )

    password1 = forms.CharField(
        label="Temporary password",
        strip=False,
        help_text=(
            "Password must contain at least 8 characters.\n" 
            "Please share it securely with the designated staff member."
        ),
        widget=forms.PasswordInput(render_value=True, attrs={
            "autocomplete": "new-password",
        }),
        error_messages={
            "required": "Please enter a temporary password.",
        },
    )

    password2 = forms.CharField(
        label="Confirm password",
        strip=False,
        widget=forms.PasswordInput(render_value=True, attrs={
            "autocomplete": "new-password",
        }),
        error_messages={
            "required": "Please confirm the temporary password.",
        },
    )

    def __init__(self, *args, editing=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.editing = editing

        if editing:
            del self.fields["password1"]
            del self.fields["password2"]

    def clean_full_name(self):
        full_name = self.cleaned_data["full_name"]

        if not re.fullmatch(r"[A-Za-z ]+", full_name):
            raise ValidationError(
                "Full name must contain letters and spaces only."
            )

        return " ".join(full_name.split())

    def clean_phone(self):
        phone = self.cleaned_data["phone"]

        if not re.fullmatch(r"[0-9-]+", phone):
            raise ValidationError(
                "Phone number must contain digits and an optional dash only."
            )

        digits = phone.replace("-", "")

        if not re.fullmatch(r"01[0-9]{8,9}", digits):
            raise ValidationError(
                "Phone number must contain 10 or 11 digits and start with 01."
            )

        if not re.fullmatch(r"01[0-9]-?[0-9]{7,8}", phone):
            raise ValidationError(
                "Please enter a valid phone number (e.g. 012-3456789)."
            )

        return phone

    def clean(self):
        cleaned = super().clean()

        if not self.editing:
            p1 = cleaned.get("password1")
            p2 = cleaned.get("password2")

            if p1 and p2 and p1 != p2:
                self.add_error(
                    "password2",
                    "Passwords do not match."
                )
                self.fields["password2"].widget.render_value = False

        return cleaned



class ShiftForm(forms.Form):
    staff = forms.ChoiceField(label="Staff")
    shift_date = forms.DateField(label="Date", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    session = forms.ChoiceField(label="Session", choices=[("", "Select")] + list(Session.choices))

    def __init__(self, *args, staff_choices=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["staff"].choices = [("", "Select")] + list(staff_choices)

class StaffProfileForm(forms.Form):
    phone = StaffForm.base_fields["phone"]

    def clean_phone(self):
        return StaffForm.clean_phone(self)

class StaffPasswordChangeForm(PasswordChangeForm):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.error_messages = self.error_messages.copy()
        self.error_messages["password_incorrect"] = (
            "The current password is incorrect."
        )

        self.fields["old_password"].label = "Current password"
        self.fields["new_password2"].label = "Confirm new password"

        self.fields["old_password"].widget.render_value = True
        self.fields["new_password1"].widget.render_value = True
        self.fields["new_password2"].widget.render_value = True

        self.fields["new_password1"].help_text = mark_safe(
            "<ul>"
            "<li>Your new password must be different from your current password.</li>"
            "<li>Your password must contain at least 8 characters.</li>"
            "<li>Your password can't be entirely numeric.</li>"
            "</ul>"
        )

    def validate_password_for_user(
        self, user, password_field_name="password2"
    ):
        password = self.cleaned_data.get("new_password1")

        if not password:
            return

        if user.check_password(password):
            self.add_error(
                "new_password1",
                "New password must be different from your current password."
            )
            return

        try:
            validate_password(
                password,
                user=user,
                password_validators=[
                    MinimumLengthValidator(min_length=8),
                    NumericPasswordValidator(),
                ],
            )

        except ValidationError as error:
            self.add_error("new_password1", error)

    def clean(self):
        cleaned = super().clean()

        errors = self.errors.as_data().get("new_password2", [])

        for error in errors:
            if error.code in (
                "password_too_short",
                "password_entirely_numeric",
                "password_too_common",
                "password_too_similar",
            ):
                self._errors["new_password2"].remove(
                    error.messages[0]
                )
                self.add_error("new_password1", error)

        if "new_password2" in self._errors:
            if not self._errors["new_password2"]:
                del self._errors["new_password2"]

        if self.has_error("new_password2", "password_mismatch"):
            self.fields["new_password2"].widget.render_value = False

        return cleaned

    def validate_password_for_user(self, user, password_field_name="password2"):
        password = self.cleaned_data.get(password_field_name)

        if not password:
            return

        if user.check_password(password):
            self.add_error(
                password_field_name,
                "New password must be different from your old password."
            )
            return

        try:
            validate_password(
                password,
                user=user,
                password_validators=[
                    MinimumLengthValidator(min_length=8),
                    NumericPasswordValidator(),
                ],
            )
        except ValidationError as error:
            self.add_error(password_field_name, error)