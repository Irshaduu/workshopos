"""Checks what was typed about a shop (ADR-0005, docs/rules/shops.md)."""

from django import forms
from django.utils.translation import gettext_lazy as _

from apps.core.text import kept_as_typed
from apps.suppliers.models import (
    ADDRESS_MAX_LENGTH,
    NAME_MAX_LENGTH,
    PHONE_MAX_LENGTH,
    TYPE_A_NAME,
)


class WordsField(forms.CharField):
    """A box for words, read as they are kept: the capitals as typed, the spaces tidied (SHOP-4).
    Its opening value is read the same way, so a box changed only by its spaces is no change."""

    def to_python(self, value):
        return kept_as_typed(super().to_python(value))


def text_box(**attrs):
    """A box in a shop's card, with no suggestions from the browser."""
    return forms.TextInput(attrs={"class": "field__input", "autocomplete": "off", **attrs})


class ShopForm(forms.Form):
    """New shop's card, and Edit shop's when it is given the shop (SHOP-4, SHOP-6, SHOP-7).

    Each box of Edit shop keeps the value its card opened with, in a hidden opening value, so
    changes() gives only what this person changed (ADR-0030). The name's one rule this form
    cannot check, that it is free, comes from the service.
    """

    name = WordsField(
        label=_("Name"),
        max_length=NAME_MAX_LENGTH,
        error_messages={"required": TYPE_A_NAME},
        widget=text_box(autocapitalize="words", spellcheck="false"),
    )
    phone = WordsField(
        label=_("Phone (optional)"),
        required=False,
        max_length=PHONE_MAX_LENGTH,
        widget=text_box(inputmode="tel"),
    )
    address = WordsField(
        label=_("Address (optional)"),
        required=False,
        max_length=ADDRESS_MAX_LENGTH,
        widget=text_box(autocapitalize="words", spellcheck="false"),
    )

    def __init__(self, *args, may_see_phone, shop=None, **kwargs):
        super().__init__(*args, **kwargs)
        if not may_see_phone:
            # A role that may not see a shop's phone may not type one either (ROLE-13, SHOP-77).
            del self.fields["phone"]
        if shop is not None:
            for name, field in self.fields.items():
                field.initial = getattr(shop, name)
                field.show_hidden_initial = True
        if shop is None or self.is_bound:
            # New shop starts with the name, and a refused card comes back to it: the only box
            # a browser can send wrong, because the others stop at their length.
            self.fields["name"].widget.attrs["autofocus"] = True

    def changes(self):
        """The boxes this person changed since the card opened, as they are kept (SHOP-7)."""
        return {name: self.cleaned_data[name] for name in self.changed_data}
