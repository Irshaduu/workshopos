"""Checks what was typed about a shop, a part bought from one, and a payment to one (ADR-0005,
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

from apps.audit.selectors import earliest_money_date
from apps.core.forms import opened_with
from apps.core.money import MoneyFormField, PaymentMethod, check_typed
from apps.core.text import kept_as_typed
from apps.suppliers.models import (
    ADDRESS_MAX_LENGTH,
    MONEY_BOXES,
    NAME_MAX_LENGTH,
    NOTE_MAX_LENGTH,
    ORDERED_FOR_MAX_LENGTH,
    PAID_BY,
    PART_BOXES,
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
from apps.suppliers.selectors import has_cash_purchase, shops_to_choose
from apps.suppliers.services import WHY_DELETED, TypedPay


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
    """What the line of a sum shows (SHOP-24): the quantity, the price per unit and their amount,
    or why the two come to too much (SHOP-25). With no price it has no amount: the part is not
    priced."""
    return {
        "quantity": quantity_words(quantity),
        "shop_price": shop_price,
        "amount": amount_of(quantity, shop_price),
        "problem": amount_problem(quantity, shop_price),
    }


class PaidByField(forms.ChoiceField):
    """How a part at Cash purchase is paid, as it is saved: in cash unless another way is chosen
    (SHOP-69). A send with no such box, like one from a page opened before the workshop had Cash
    purchase, is cash too."""

    def __init__(self, **kwargs):
        super().__init__(
            label=_("Paid by"),
            choices=PaymentMethod,
            initial=PaymentMethod.CASH,
            required=False,
            widget=forms.Select(attrs={"class": "field__input"}),
            **kwargs,
        )

    def clean(self, value):
        return super().clean(value) or PaymentMethod.CASH.value


class RowForm(forms.Form):
    """Boxes in one row that scrolls sideways on a phone, in the order they are filled (SHOP-37,
    SHOP-50), so a refused box may be out of view."""

    def refuse(self, refusal):
        """Shows why a service refused, beside the box it is about, or under the row when this form
        has no such box, as one its role may not change."""
        if not hasattr(refusal, "error_dict"):
            self.add_error(None, refusal)
            return
        for box, reasons in refusal.error_dict.items():
            self.add_error(box if box in self.fields else None, reasons)

    def point_at_the_problem(self):
        """The first box with an error takes the keyboard when a refused form comes back, which
        brings it into view."""
        for field in self.fields.values():
            field.widget.attrs.pop("autofocus", None)
        first = next((name for name in self.fields if name in self.errors), None)
        if first is not None:
            self.fields[first].widget.attrs["autofocus"] = True


class PartForm(RowForm):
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
    shop_price = MoneyFormField(
        label=_("Shop price"),
        is_per_unit=True,
        allow_zero=True,
        required=False,
        help_text=_("With GST, as you pay it."),
    )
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


class ShopSelect(forms.Select):
    """The list of shops, with a mark on Cash purchase, so the page shows Paid by only there
    (SHOP-69)."""

    def create_option(self, name, value, *args, **kwargs):
        option = super().create_option(name, value, *args, **kwargs)
        if value and value.instance.is_cash_purchase:
            option["attrs"]["data-paid-on-the-spot"] = True
        return option


class ShopChoiceField(forms.ModelChoiceField):
    """The shop a part was bought from, by its name."""

    widget = ShopSelect(attrs={"class": "field__input"})

    def label_from_instance(self, shop):
        if shop.is_cash_purchase:
            return _("Cash purchase, paid on the spot")
        return shop.shown_name()


class AddPartForm(PartForm):
    """Add a part's row on Parts in hand (SHOP-37): the shop first, among those turned on
    (SHOP-14), a quantity of 1, and both days today, as v1's (SHOP-26). Paid by is there for a role
    that types a price, once the workshop has Cash purchase (SHOP-69)."""

    shop = ShopChoiceField(
        label=_("Shop"),
        queryset=Shop.objects.none(),
        empty_label=_("Choose"),
        error_messages={
            "required": _("Choose the shop."),
            "invalid_choice": _("This shop can no longer be chosen. Choose another."),
        },
    )
    method = PaidByField()
    field_order = (
        "shop",
        "name",
        "ordered_for",
        "quantity",
        "shop_price",
        "method",
        "ordered_on",
        "received_on",
    )

    def __init__(self, *args, workshop, **kwargs):
        kwargs.setdefault("auto_id", "add-%s")
        super().__init__(*args, **kwargs)
        self.fields["shop"].queryset = shops_to_choose(workshop)
        if "shop_price" not in self.fields or not has_cash_purchase(workshop):
            del self.fields["method"]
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


#: The boxes a part's card may open without.
NOT_ON_EVERY_CARD = ("quantity", "shop_price", "ordered_on", PAID_BY, "reason")


class ChangePartForm(PartForm):
    """A part's card, from its pencil (SHOP-29): each box keeps the value the card opened with, so
    only what this person changed is saved, and a price someone else changed first is never written
    over (SHOP-82). A priced part's card also asks why, for a change that moves its amount
    (SHOP-30); only the service knows whether it did.

    At Cash purchase the price is what is paid, so the card asks how (SHOP-69). A part paid there,
    with its `payment`, keeps its day, and while Office may not change that money any more,
    `refusal` says why in place of its boxes (SHOP-71).
    """

    method = PaidByField(help_text=_("Saved as paid on the day it was ordered."))
    reason = forms.CharField(
        label=_("Why does the amount change?"),
        required=False,
        max_length=REASON_MAX_LENGTH,
        help_text=_("Kept in the change history, with the amount before and after."),
        widget=text_box(),
    )

    def __init__(self, *args, part, payment=None, refusal=None, **kwargs):
        kwargs.setdefault("auto_id", "part-%s")
        super().__init__(*args, **kwargs)
        self.part, self.payment, self.refusal = part, payment, refusal
        for box in PART_BOXES:
            self.fields[box].initial = getattr(part, box)
        if payment is not None:
            self.fields[PAID_BY].initial = payment.method
            self.fields[PAID_BY].help_text = ""
            self.fields["reason"].label = _("Why does it change?")
            self.fields["reason"].help_text = _(
                "Kept in the change history, with what was paid before and after."
            )
        for box in (*PART_BOXES, PAID_BY):
            self.fields[box].show_hidden_initial = True
        for box in self._left_out():
            del self.fields[box]
        if "shop_price" in self.fields:
            self.fields["shop_price"].widget.attrs["autofocus"] = True

    def _left_out(self):
        """The boxes this card has not. A card that was sent is read with the boxes it was opened
        with, even when the part was paid or its edit window passed meanwhile: so what was typed in
        them is refused in words by the service, never dropped in silence."""
        if self.is_bound:
            left_out = {box for box in NOT_ON_EVERY_CARD if box not in self.data}
            if self.part.is_priced and "shop_price" in self.data:
                # A price always comes with its why, so a send without one is asked for it.
                left_out.discard("reason")
            return left_out
        left_out = set()
        if not self.part.is_priced:
            # Typing the first price is no change, so nothing asks why (CHANGE-7).
            left_out.add("reason")
        if self.payment is not None:
            left_out.add("ordered_on")
        if not self.part.shop.is_cash_purchase:
            left_out.add(PAID_BY)
        if self.refusal is not None:
            left_out |= {*MONEY_BOXES, PAID_BY, "reason"}
        return left_out

    def typed(self):
        """Every box this card has but its reason, as it was typed, once the card is valid."""
        return {box: self.cleaned_data[box] for box in (*PART_BOXES, PAID_BY) if box in self.fields}

    def opened(self):
        """What each of them held as the card opened, for the service to tell what this person
        changed, and what someone else did meanwhile (SHOP-82). One the send does not hold, or that
        cannot be read, is left out, so it never matches a saved value."""
        found = {}
        for box in (*PART_BOXES, PAID_BY):
            if box not in self.fields or (held := opened_with(self, box)) is None:
                continue
            try:
                found[box] = self.fields[box].to_python(held)
            except ValidationError:
                continue
        return found

    def nothing_typed(self):
        """Whether this person changed no box. Paid by is none for a part that is not paid: it says
        how, and the price pays."""
        changed = set(self.changed_data) & {*PART_BOXES, PAID_BY}
        return not (changed if self.payment is not None else changed - {PAID_BY})


class DeleteForm(forms.Form):
    """Why a part, a payment or a discount is deleted (SHOP-31, SHOP-62): `model` is which. Its box
    has an id of its own, because another card's reason box may be on the same page."""

    reason = forms.CharField(
        label=_("Why is it deleted?"), max_length=REASON_MAX_LENGTH, widget=text_box()
    )

    def __init__(self, *args, model, **kwargs):
        kwargs.setdefault("auto_id", "delete-%s")
        super().__init__(*args, **kwargs)
        self.fields["reason"].error_messages["required"] = WHY_DELETED[model]


class SumForm(forms.Form):
    """The quantity and the price as they are typed, for their sum (SHOP-24)."""

    quantity = QuantityFormField()
    shop_price = MoneyFormField(allow_zero=True, required=False)


# ---------------------------------------------------------------------------------------
# Paying a shop (SHOP-50 to SHOP-57)
# ---------------------------------------------------------------------------------------


class PayForm(RowForm):
    """Record a payment (SHOP-50, SHOP-56): one row, in the order it is filled. Its day opens on
    today, and offers the days this person may date money, though only the server decides
    (CHANGE-13 to CHANGE-16). The rules that need what is to pay are the service's (check_pay)."""

    paid_on = forms.DateField(
        label=_("Day"),
        error_messages={
            "required": _("Pick the day it was paid."),
            "invalid": _("Pick the day it was paid."),
        },
        widget=forms.DateInput(
            attrs={"type": "date", "aria-label": _("The day it was paid")}, format="%Y-%m-%d"
        ),
    )
    amount = MoneyFormField(label=_("Amount"), required=False)
    discount = MoneyFormField(label=_("Discount"), required=False)
    method = forms.ChoiceField(
        label=_("Method"),
        choices=PaymentMethod,
        initial=PaymentMethod.CASH,
        widget=forms.Select(attrs={"class": "field__input"}),
    )
    note = WordsField(
        label=_("Note (optional)"),
        required=False,
        max_length=NOTE_MAX_LENGTH,
        widget=text_box(),
    )

    def __init__(self, *args, workshop, user, **kwargs):
        kwargs.setdefault("auto_id", "pay-%s")
        super().__init__(*args, **kwargs)
        today = timezone.localdate()
        self.fields["paid_on"].initial = today
        days = {"max": today.isoformat()}
        if (earliest := earliest_money_date(workshop, user, today)) is not None:
            days["min"] = earliest.isoformat()
        self.fields["paid_on"].widget.attrs.update(days)
        for box in ("amount", "discount"):
            self.fields[box].widget.attrs.update(
                {"class": "field__input pay__amount num", "autocomplete": "off"}
            )

    def typed(self):
        """What was typed, once it is valid, for the service."""
        return TypedPay(**self.cleaned_data)
