"""Checks what was typed about a shop and about a part bought from one (ADR-0005,
docs/rules/shops.md).

A part's form holds only what its role may change: Floor's has no price box at all (SHOP-32,
ROLE-13).
"""

from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.forms import opened_with
from apps.core.money import MoneyFormField, check_typed
from apps.core.text import kept_as_typed
from apps.suppliers.models import (
    ADDRESS_MAX_LENGTH,
    MONEY_BOXES,
    NAME_MAX_LENGTH,
    ORDERED_FOR_MAX_LENGTH,
    PART_NAME_MAX_LENGTH,
    PHONE_MAX_LENGTH,
    QUANTITY_ABOVE_ZERO,
    QUANTITY_DIGITS,
    QUANTITY_PLACES,
    SMALLEST_QUANTITY,
    TYPE_A_NAME,
    TYPE_THE_ORDERED_DAY,
    TYPE_THE_PART,
    Shop,
    amount_of,
    amount_problem,
    days_problems,
    quantity_words,
)
from apps.suppliers.selectors import shops_to_choose
from apps.suppliers.services import WHY_DELETED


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


# ---------------------------------------------------------------------------------------
# A shop part (SHOP-18 to SHOP-33, SHOP-82)
# ---------------------------------------------------------------------------------------

#: The longest reason a kept change holds (CHANGE-5).
REASON_MAX_LENGTH = 255
QUANTITY_TOO_LONG = _("A quantity has at most 6 digits before the point and 2 after.")


class QuantityFormField(forms.DecimalField):
    """The box for a quantity (SHOP-21): a text box with a number keypad, read as strictly as a
    money box, so a comma is refused and never guessed (ADR-0029)."""

    widget = forms.TextInput(attrs={"inputmode": "decimal"})
    default_error_messages = {
        "required": _("Type a quantity."),
        "invalid": _("Type the quantity in numbers, like 4 or 6.5."),
        "max_digits": QUANTITY_TOO_LONG,
        "max_whole_digits": QUANTITY_TOO_LONG,
        "max_decimal_places": QUANTITY_TOO_LONG,
    }

    def __init__(self, **kwargs):
        super().__init__(max_digits=QUANTITY_DIGITS, decimal_places=QUANTITY_PLACES, **kwargs)
        self.validators.append(MinValueValidator(SMALLEST_QUANTITY, QUANTITY_ABOVE_ZERO))

    def to_python(self, value):
        if isinstance(value, str) and (typed := value.strip()):
            check_typed(typed, self)
            value = typed
        return super().to_python(value)

    def prepare_value(self, value):
        """A saved quantity ready to type over: 4.00 shows as 4, and 6.50 as 6.5. What a person
        typed stays as it was."""
        if not isinstance(value, Decimal | int):
            return value
        return f"{Decimal(value).normalize():f}"


def day_box():
    """A part's day. The browser's own date box, which stops at today, but only the server
    decides (SHOP-26)."""
    return forms.DateInput(format="%Y-%m-%d", attrs={"class": "field__input", "type": "date"})


def sum_parts(quantity, shop_price):
    """What the line of a sum shows (SHOP-24): the quantity, the price each and their amount, or
    why the two come to too much (SHOP-25). With no price it has no amount: the part is not
    priced."""
    return {
        "quantity": quantity_words(quantity),
        "shop_price": shop_price,
        "amount": amount_of(quantity, shop_price),
        "problem": amount_problem(quantity, shop_price),
    }


class PartForm(forms.Form):
    """The boxes of a shop part, in the order they are filled (SHOP-20, SHOP-37). The two boxes
    that are money ask the server for their sum while someone types (SHOP-24)."""

    name = WordsField(
        label=_("Part"),
        max_length=PART_NAME_MAX_LENGTH,
        error_messages={"required": TYPE_THE_PART},
        widget=text_box(),
    )
    ordered_for = WordsField(
        label=_("Ordered for"),
        required=False,
        max_length=ORDERED_FOR_MAX_LENGTH,
        widget=text_box(),
    )
    quantity = QuantityFormField(label=_("Quantity"))
    shop_price = MoneyFormField(label=_("Shop price each"), allow_zero=True, required=False)
    ordered_on = forms.DateField(
        label=_("Ordered"),
        error_messages={
            "required": TYPE_THE_ORDERED_DAY,
            "invalid": _("Type a date, day first."),
        },
        widget=day_box(),
    )
    received_on = forms.DateField(
        label=_("Received"),
        required=False,
        error_messages={"invalid": _("Type a date, day first.")},
        widget=day_box(),
    )

    def __init__(self, *args, may_price=True, **kwargs):
        super().__init__(*args, **kwargs)
        if not may_price:
            # Left out, never hidden: a price sent by hand is not even read (SHOP-32, ROLE-13).
            del self.fields["shop_price"]
        today = timezone.localdate().isoformat()
        for box in ("ordered_on", "received_on"):
            self.fields[box].widget.attrs["max"] = today
        for box in MONEY_BOXES:
            if box in self.fields:
                self.fields[box].widget.attrs.update(
                    {"class": "field__input num", "autocomplete": "off"}
                )
                if may_price:
                    self.fields[box].widget.attrs.update(self._asks_the_sum())

    @property
    def sum_id(self):
        """The id of the line that shows the sum while it is typed (SHOP-24)."""
        return self.auto_id % "sum"

    @property
    def sum(self):
        """What that line shows as the page opens, from the boxes as they show: the saved part's,
        or what a refused form brings back. Nothing when one of them cannot be read."""
        if self.is_bound:
            self.is_valid()
            shown = self.cleaned_data
        else:
            shown = {box: self[box].initial for box in MONEY_BOXES if box in self.fields}
        if shown.get("quantity") is None or "shop_price" not in shown:
            return None
        return sum_parts(shown["quantity"], shown["shop_price"])

    def _asks_the_sum(self):
        """What makes the quantity and the price ask the server for their sum, 300 ms after the
        last key, as a list's search does (SHOP-24, ADR-0016). They send only each other, never
        the words beside them, and a newer ask stops an older one, whichever box it came from."""
        boxes = ", ".join(f"#{self.auto_id % box}" for box in MONEY_BOXES)
        return {
            "hx-get": reverse("suppliers:part_sum"),
            "hx-trigger": "input changed delay:300ms",
            "hx-include": boxes,
            "hx-target": f"#{self.sum_id}",
            "hx-swap": "innerHTML",
            "hx-sync": "closest form:replace",
        }

    def point_at_the_problem(self):
        """The first box with an error takes the keyboard when a refused form comes back, so a box
        out of view in a row that scrolls is seen (SHOP-37)."""
        for field in self.fields.values():
            field.widget.attrs.pop("autofocus", None)
        first = next((name for name in self.fields if name in self.errors), None)
        if first is not None:
            self.fields[first].widget.attrs["autofocus"] = True

    def clean(self):
        cleaned = super().clean()
        problems = days_problems(cleaned.get("ordered_on"), cleaned.get("received_on"))
        if cleaned.get("quantity") is not None and (
            problem := amount_problem(cleaned["quantity"], cleaned.get("shop_price"))
        ):
            problems["shop_price"] = problem
        for box, problem in problems.items():
            self.add_error(box, problem)
        return cleaned


class AddPartForm(PartForm):
    """Add a part's row on Parts in hand (SHOP-37): the shop first, among those turned on
    (SHOP-14), a quantity of 1, and both days today, as v1's (SHOP-26)."""

    shop = forms.ModelChoiceField(
        label=_("Shop"),
        queryset=Shop.objects.none(),
        empty_label=_("Choose"),
        error_messages={
            "required": _("Choose the shop."),
            "invalid_choice": _("This shop can no longer be chosen. Choose another."),
        },
        widget=forms.Select(attrs={"class": "field__input"}),
    )
    field_order = (
        "shop",
        "name",
        "ordered_for",
        "quantity",
        "shop_price",
        "ordered_on",
        "received_on",
    )

    def __init__(self, *args, workshop, **kwargs):
        kwargs.setdefault("auto_id", "add-%s")
        super().__init__(*args, **kwargs)
        self.fields["shop"].queryset = shops_to_choose(workshop)
        # An example, as v1's, because the box is for words, never a picker.
        self.fields["ordered_for"].widget.attrs["placeholder"] = _("BMW 320d")
        today = timezone.localdate()
        self.initial = {"quantity": 1, "ordered_on": today, "received_on": today, **self.initial}

    @property
    def sum(self):
        """Nothing on a new form: its quantity of 1 is not typed yet."""
        return super().sum if self.is_bound else None

    @property
    def any_shop(self):
        """Whether there is a shop to choose: with none turned on, the card says so (SHOP-37)."""
        return self.fields["shop"].queryset.exists()


#: The boxes of a part's card, in their order. Its shop is never one of them (SHOP-29).
PART_BOXES = ("name", "ordered_for", "quantity", "shop_price", "ordered_on", "received_on")


class ChangePartForm(PartForm):
    """A part's card, from its pencil (SHOP-29): each box keeps the value the card opened with, so
    changes() gives only what this person changed, and a price someone else changed first is never
    written over (SHOP-82). A priced part's card also asks why, for a change that moves its amount
    (SHOP-30); only the service knows whether it did."""

    reason = forms.CharField(
        label=_("Why does the amount change?"),
        required=False,
        max_length=REASON_MAX_LENGTH,
        help_text=_("Kept in the change history, with the amount before and after."),
        widget=text_box(),
    )

    def __init__(self, *args, part, **kwargs):
        kwargs.setdefault("auto_id", "part-%s")
        super().__init__(*args, **kwargs)
        self.part = part
        for box in PART_BOXES:
            self.fields[box].initial = getattr(part, box)
            self.fields[box].show_hidden_initial = True
        if not part.is_priced:
            # Typing the first price is no change, so nothing asks why (CHANGE-7).
            del self.fields["reason"]
        self.fields["shop_price"].widget.attrs["autofocus"] = True

    def changes(self):
        """The boxes this person changed since the card opened (SHOP-82)."""
        return {box: self.cleaned_data[box] for box in self.changed_data if box in PART_BOXES}

    def opened(self):
        """The quantity and the price the card opened with, for the service to compare with the
        part as it is now (SHOP-82). One the send does not hold, or that cannot be read, is left
        out, so it never matches a saved quantity."""
        found = {}
        for box in MONEY_BOXES:
            try:
                found[box] = self.fields[box].to_python(opened_with(self, box))
            except ValidationError:
                continue
        return found


class DeletePartForm(forms.Form):
    """Why a part is deleted (SHOP-31). Its box has an id of its own, because a part's card may be
    on the same page."""

    reason = forms.CharField(
        label=_("Why is it deleted?"),
        max_length=REASON_MAX_LENGTH,
        error_messages={"required": WHY_DELETED},
        widget=text_box(),
    )

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("auto_id", "delete-%s")
        super().__init__(*args, **kwargs)


class SumForm(forms.Form):
    """The quantity and the price as they are typed, for their sum (SHOP-24)."""

    quantity = QuantityFormField()
    shop_price = MoneyFormField(allow_zero=True, required=False)
