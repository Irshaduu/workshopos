"""Checks what was typed on the sign-in pages and on Logins and devices (ADR-0005)."""

import re

from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from apps.accounts.selectors import (
    DEVICE_CODE_LENGTH,
    DEVICE_CODE_LETTERS,
    role_takes_device_code,
)

#: A device code once it is tidied: 8 letters from the 20 (SIGN-51).
DEVICE_CODE = re.compile(f"[{DEVICE_CODE_LETTERS}]{{{DEVICE_CODE_LENGTH}}}")


class WhoForm(forms.Form):
    """Step 1, for every role: an email or a device code (SIGN-2)."""

    who = forms.CharField(label=_("Email or device code"), max_length=254)

    def is_email(self):
        """Whether an email was typed: it has an @. Anything else is a device code (SIGN-2)."""
        return "@" in self.cleaned_data["who"]

    def device_code(self):
        """The device code that was typed, with capitals, spaces and the dash read as
        nothing, like BCDFGHJK for " bcdf-ghjk " (SIGN-52); None when it cannot be one."""
        code = re.sub(r"[\s-]", "", self.cleaned_data["who"]).upper()
        return code if DEVICE_CODE.fullmatch(code) else None


class NewCodeForm(forms.Form):
    """New code's card: the role of the card it was opened on, and its one box, who the
    code is for (SIGN-50, SIGN-69).

    The role comes with the card, never typed, and it must be one that signs in with a
    device code. The name is only held here: its rules need the workshop, so the service
    checks them (link_device()), and the page puts its answer under the box.
    """

    role = forms.CharField()
    name = forms.CharField(label=_("Who is it for?"), required=False)

    def clean_role(self):
        role = self.cleaned_data["role"]
        if not role_takes_device_code(role):
            raise ValidationError(_("No device code is made for this role."))
        return role


class CodeForm(forms.Form):
    """An owner's 6-digit code. Spaces are dropped, so 482 915 is 482915."""

    code = forms.CharField(label=_("6-digit code"), max_length=20)

    def clean_code(self):
        code = "".join(self.cleaned_data["code"].split())
        # Refused here, before the code is checked, so it spends no try.
        if not re.fullmatch(r"[0-9]{6}", code):
            raise ValidationError(_("The code has 6 digits."))
        return code
