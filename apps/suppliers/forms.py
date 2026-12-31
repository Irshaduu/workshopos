"""Checks what was typed about a shop, a part bought from one, a purchase of stock, and a payment
to a shop (ADR-0005, docs/rules/shops.md, docs/rules/stock.md).

A part's form holds only what its role may change: Floor's has no price box at all (SHOP-32,
ROLE-13).
"""

import copy
import uuid
from dataclasses import dataclass, replace
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.template.defaultfilters import floatformat
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.audit.selectors import earliest_money_date
from apps.core.forms import (
    OpensOnToday,
    WordsField,
    key_sent,
    opened_with,
    refuse,
    text_box,
)
from apps.core.money import MoneyFormField, PaymentMethod
from apps.core.quantity import QuantityFormField, quantity_words
from apps.inventory.models import Product, unit_problem
from apps.suppliers.models import (
    ADDRESS_MAX_LENGTH,
    BILL_NUMBER_MAX_LENGTH,
    MONEY_BOXES,
    NAME_MAX_LENGTH,
    NOTE_MAX_LENGTH,
    ORDERED_FOR_MAX_LENGTH,
    PAID_BY,
    PART_BOXES,
    PART_NAME_MAX_LENGTH,
    PHONE_MAX_LENGTH,
    TYPE_A_NAME,
    TYPE_THE_ORDERED_DAY,
    TYPE_THE_PART,
    PurchaseLine,
    Shop,
    amount_of,
    amount_problem,
    days_problems,
    wrong_days,
)
from apps.suppliers.purchase_check import (
    Answers,
    Came,
    Said,
    TypedLine,
    TypedPurchase,
    typed_as,
)
from apps.suppliers.selectors import (
    LastBill,
    LinePrice,
    has_cash_purchase,
    shops_to_choose,
)
from apps.suppliers.services import NO_GOODS, WHY_DELETED, TypedPay, wrong_sums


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


def day_box(attrs=None):
    """A part's day, or a bill's. The browser's own date box, and only the server decides which days
    it takes (SHOP-26, STOCK-27). Back to a page never fills in the day of the paper before."""
    attrs = {"class": "field__input", "type": "date", "autocomplete": "off"} | (attrs or {})
    return forms.DateInput(format="%Y-%m-%d", attrs=attrs)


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


def asks_as_it_is_typed(address, *, boxes, line):
    """What makes a money box ask the server what the boxes come to, 300 ms after the last key, as a
    list's search does (SHOP-24, SHOP-89, ADR-0016). They send only each other, by their ids, never
    the words beside them, and a newer ask stops an older one, whichever box it came from. The
    answer goes in the line under them, by its id. The same figure typed again is asked again (no
    `changed` here), because the first ask may have failed on a weak network."""
    return {
        "hx-get": address,
        "hx-trigger": "input delay:300ms",
        "hx-include": ", ".join(f"#{box}" for box in boxes),
        "hx-target": f"#{line}",
        "hx-swap": "innerHTML",
        "hx-sync": "closest form:replace",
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
        asks_the_sum = asks_as_it_is_typed(
            reverse("suppliers:part_sum"),
            boxes=[self.auto_id % box for box in MONEY_BOXES],
            line=self.sum_id,
        )
        for box in MONEY_BOXES:
            if box in self.fields:
                self.fields[box].widget.attrs.update(
                    {"class": "field__input num", "autocomplete": "off"}
                )
                if may_price:
                    self.fields[box].widget.attrs.update(asks_the_sum)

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


class AddPartForm(OpensOnToday, PartForm):
    """Add a part's row on Parts in hand (SHOP-37): the shop first, among those turned on
    (SHOP-14), a quantity of 1, and both days today, as v1's (SHOP-26). At Cash purchase the ordered
    day is its payment's too, and the page stays open, so neither day is ever an old page's today
    (SHOP-70, CHANGE-20). Paid by is there for a role that types a price, once the workshop has Cash
    purchase (SHOP-69)."""

    opens_on_today = ("ordered_on", "received_on")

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
    """Why a part, a payment, a discount or a purchase is deleted (SHOP-31, SHOP-62, STOCK-28):
    `model` is which. Its box has an id of its own, because another card's reason box may be on the
    same page."""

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
# Paying a shop (SHOP-50 to SHOP-57, SHOP-89)
# ---------------------------------------------------------------------------------------

#: What Add a discount sends when no script opens its box in place (SHOP-56).
ADD_DISCOUNT = "add_discount"


class AmountsForm(forms.Form):
    """The two money boxes of Record a payment, the amount and the discount (SHOP-50, SHOP-56), read
    alone for the line that says what is left (SHOP-89), and the day they are for, because a like
    payment is looked for near it (SHOP-90)."""

    paid_on = forms.DateField(required=False)
    amount = MoneyFormField(label=_("Amount"), required=False)
    discount = MoneyFormField(label=_("Discount"), required=False)

    def amounts(self):
        """What the two hold, by box, and their day; nothing while one of the two cannot be read or
        was refused, so the line never says what a figure it could not count would leave."""
        boxes = ("amount", "discount")
        if not self.is_bound or any(box in self.errors for box in boxes):
            return {}
        day = self.cleaned_data.get("paid_on") or timezone.localdate()
        return {box: self.cleaned_data[box] for box in boxes} | {"day": day}


class PayForm(OpensOnToday, AmountsForm):
    """Record a payment (SHOP-50, SHOP-56): one row, in the order it is filled. Its day opens on
    today, and offers the days this person may date money, though only the server decides
    (CHANGE-13 to CHANGE-16). Its two money boxes ask `asks_at`, the shop's own address, what is
    left while someone types (SHOP-89). The rules that need what is to pay are the service's
    (check_pay)."""

    paid_on = forms.DateField(
        label=_("Day"),
        error_messages={
            "required": _("Pick the day it was paid."),
            "invalid": _("Pick the day it was paid."),
        },
        widget=forms.DateInput(
            attrs={
                "type": "date",
                "autocomplete": "off",
                "aria-label": _("The day it was paid"),
            },
            format="%Y-%m-%d",
        ),
    )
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
    field_order = ("paid_on", "amount", "discount", "method", "note")

    def __init__(self, *args, workshop, user, asks_at, **kwargs):
        kwargs.setdefault("auto_id", "pay-%s")
        super().__init__(*args, **kwargs)
        today = timezone.localdate()
        self.fields["paid_on"].initial = today
        days = {"max": today.isoformat()}
        if (earliest := earliest_money_date(workshop, user, today)) is not None:
            days["min"] = earliest.isoformat()
        self.fields["paid_on"].widget.attrs.update(days)
        asks_what_is_left = asks_as_it_is_typed(
            asks_at,
            boxes=[self.auto_id % box for box in ("amount", "discount", "paid_on")],
            line=self.left_id,
        )
        for box in ("amount", "discount"):
            self.fields[box].widget.attrs.update(
                {"class": "field__input pay__amount num", "autocomplete": "off"}
            )
            self.fields[box].widget.attrs.update(asks_what_is_left)

    @property
    def left_id(self):
        """The id of the words that say what is left (SHOP-89)."""
        return self.auto_id % "left"

    @property
    def shows_discount(self):
        """Whether the Discount box stands open in the row: while it holds something, or when Add a
        discount was sent with no script (SHOP-56)."""
        return bool(self["discount"].value()) or ADD_DISCOUNT in self.data

    @property
    def is_discount_alone(self):
        """Whether only a discount is typed, so its button says Save discount (SHOP-56)."""
        return bool(self["discount"].value()) and not self["amount"].value()

    def typed(self):
        """What was typed, once it is valid, for the service."""
        return TypedPay(**self.cleaned_data)


# ---------------------------------------------------------------------------------------
# A purchase of stock (STOCK-19 to STOCK-28, STOCK-57)
# ---------------------------------------------------------------------------------------


#: The ids of a purchase's boxes on its page: purchase-total, purchase-quantity-<the row's id>.
PURCHASE_IDS = "purchase-%s"


def quantity_box(row_id):
    """The name of a row's first box. What says which product the row is stands beside it, under
    row-<its id>."""
    return f"quantity-{row_id}"


def amount_box(row_id):
    return f"amount-{row_id}"


def count_boxes(product):
    """The names of what a count's question sends about a product's goods: the answer picked, which
    question it was picked under, and the answer that stood there already (STOCK-11, STOCK-37). By
    the product, because it is asked once for all its rows."""
    return f"count-{product}", f"count-about-{product}", f"count-was-{product}"


#: What the tick on a bill that is here already sends: the older bill that this one is not
#: (STOCK-36). A name of its own, because New product's card has an answer called another.
ANOTHER_BILL = "another_bill"


@dataclass(frozen=True)
class GoodsRow:
    """One row of a purchase's page (STOCK-22): its id, the key of its line when that is saved
    already; its product; that line; and the last bill that had the product, of any shop and of this
    one (STOCK-23, STOCK-63)."""

    id: uuid.UUID
    product: Product
    line: PurchaseLine | None = None
    last: LastBill | None = None
    here: LastBill | None = None


def rows_sent(data):
    """The rows a page sent, in their order: each one's id and its product's key. One that cannot be
    read is none of ours, and an id is one row, however it is written."""
    found = {}
    for name, value in data.items():
        if name.startswith("row-"):
            try:
                found[uuid.UUID(name.removeprefix("row-"))] = uuid.UUID(value)
            except ValueError:
                continue
    return list(found.items())


def rows_with(data, product):
    """The rows a page sent, with one for this product to be typed in, and which of them that is, by
    its place (STOCK-22): the row it has that is still empty; one more right under its last, once it
    is typed, because a bill may list one oil in two can sizes; or a new one at the end."""
    rows = rows_sent(data)
    its_own = [place for place, (_row, key) in enumerate(rows) if key == product]
    for place in its_own:
        row, _key = rows[place]
        if not any(data.get(box, "").strip() for box in (quantity_box(row), amount_box(row))):
            return rows, place
    place = its_own[-1] + 1 if its_own else len(rows)
    rows.insert(place, (uuid.uuid7(), product))
    return rows, place


def bill_box(**attrs):
    """A box for a figure of the bill. Its empty placeholder lets the page's styles tell an empty
    box from a filled one, so a typed row shows (static/css/long-row.css)."""
    return forms.TextInput(
        attrs={
            "class": "field__input num",
            "inputmode": "decimal",
            "autocomplete": "off",
            "placeholder": " ",
            **attrs,
        }
    )


def why_box(**attrs):
    """Why a purchase changes (STOCK-28)."""
    return forms.CharField(
        label=_("Why does it change?"),
        required=False,
        max_length=REASON_MAX_LENGTH,
        help_text=_("Kept in the change history, with every figure before and after."),
        widget=text_box(**attrs),
    )


#: The boxes that stand on the card about the total alone (STOCK-37).
CARD_BOXES = ("gst", "card_reason")


class PurchaseForm(forms.Form):
    """New purchase's page, and a purchase's change when it is given the purchase (STOCK-19 to
    STOCK-28): what the shop's bill prints at its top, a row for each product with its quantity and
    its amount, and Total on the bill. Only the rows filled are saved.

    On a change each box keeps the value its page opened with, so only what this person changed is
    saved (ADR-0030), and why is asked once something of it is money or goods. What the page asked
    is read from the send itself: only the service knows whether it fits (STOCK-37). With
    `answers_card` false, what a closed card still holds counts for nothing.
    """

    bill_number = WordsField(
        label=_("Bill number"),
        required=False,
        max_length=BILL_NUMBER_MAX_LENGTH,
        widget=text_box(spellcheck="false", **{"aria-describedby": "bill-hint"}),
    )
    # It names no last day, as other days do: a page left open past midnight would refuse the new
    # day's bill (STOCK-27). A day in the future is the server's to refuse.
    bill_date = forms.DateField(
        label=_("Bill date"),
        error_messages={
            "required": _("Type the bill's date. No date on it? Type the day the goods came."),
            "invalid": _("Type a date, day first."),
        },
        widget=day_box({"aria-describedby": "bill-hint bill-asks"}),
    )
    total = MoneyFormField(
        label=_("Total on the bill"),
        allow_zero=True,
        help_text=_("This bill only, without an old balance or a payment."),
        error_messages={"required": _("Type the total of the bill.")},
        widget=bill_box(**{"aria-describedby": "purchase-total_helptext total-says"}),
    )
    reason = why_box(**{"aria-describedby": "purchase-reason_helptext why-says"})
    #: The same on the card that opens the figures under the lines again, because the page's own box
    #: cannot be reached under it. A box of its own, so what a closed card holds is never kept for
    #: another change.
    card_reason = why_box()
    # Empty is an answer too: the bill adds none. A bill may have parts for a car on it as well,
    # with a GST of their own, so the box asks for that of these products.
    gst = MoneyFormField(
        label=_("GST on these products"),
        help_text=_("Empty when the bill adds none."),
        allow_zero=True,
        zero_is_empty=True,
        required=False,
        widget=bill_box(),
    )

    def __init__(self, *args, rows, purchase=None, answers_card=False, **kwargs):
        kwargs.setdefault("auto_id", PURCHASE_IDS)
        super().__init__(*args, **kwargs)
        self.rows, self.purchase, self.answers_card = list(rows), purchase, answers_card
        if purchase is None:
            del self.fields["reason"]
        else:
            saved = typed_as(purchase, ())
            for box in ("bill_number", "bill_date", "total"):
                self.fields[box].initial = getattr(saved, box)
                self.fields[box].show_hidden_initial = True
        for box in CARD_BOXES:
            if not (answers_card and box in self.data):
                # It is on the card alone, and a box never sent would refuse the whole form.
                del self.fields[box]
        for row in self.rows:
            self._add_row(row)

    def _add_row(self, row):
        words = {"name": row.product.name, "units": row.product.units}
        # What is wrong with either box stands under their row, so both name that place.
        says = {"aria-describedby": f"says-{row.id}"}
        quantity = QuantityFormField(
            label=_("Total quantity of %(name)s, in %(units)s") % words,
            required=False,
            widget=bill_box(**says),
        )
        amount = MoneyFormField(
            label=_("Total before GST for %(name)s") % words,
            allow_zero=True,
            required=False,
            widget=bill_box(**says),
        )
        if row.line is not None:
            quantity.initial, amount.initial = row.line.quantity, row.line.amount
        quantity.show_hidden_initial = amount.show_hidden_initial = self._was_there(row)
        self.fields[quantity_box(row.id)], self.fields[amount_box(row.id)] = quantity, amount

    def _was_there(self, row):
        """Whether a row was a saved line as its page opened. It may be gone since: this same change
        took it off a moment ago, or someone else did. What it opened with is in the send itself, so
        a row nobody touched is still no change (STOCK-29)."""
        return row.line is not None or f"initial-{quantity_box(row.id)}" in self.data

    def clean(self):
        cleaned = super().clean()
        for box, problem in wrong_days({"bill_date": cleaned.get("bill_date")}).items():
            self.add_error(box, problem)
        for row in self.rows:
            self._clean_row(row, cleaned)
        if self.lines():
            for box, problem in wrong_sums(self.typed()).items():
                self.add_error(box or None, problem)
        elif not self._is_a_row_wrong():
            self.add_error(None, self._nothing_left())
        self._clean_gst(cleaned)
        return cleaned

    def _is_a_row_wrong(self):
        """Whether a row says itself what is wrong with it, like one that is half typed."""
        boxes = {box(row.id) for row in self.rows for box in (quantity_box, amount_box)}
        return not boxes.isdisjoint(self.errors)

    def _clean_gst(self, cleaned):
        """A GST above the products it is on is a slip, and it would go into what each one cost
        (STOCK-24). It names no rate, because the law can change them."""
        gst = cleaned.get("gst")
        # An answer that saves nothing needs no other (STOCK-37), like "Something is typed wrong".
        if self.errors or gst is None or self.answers().saves_nothing:
            return
        goods = sum((line.amount for line in self.lines()), Decimal("0"))
        if gst > goods:
            self.add_error(
                "gst",
                _("This is more than the products themselves, %(goods)s. Type only their GST.")
                % {"goods": floatformat(goods, "-2g")},
            )

    def _clean_row(self, row, cleaned):
        """A row has both its boxes or neither (STOCK-22), and a piece is a whole number (STOCK-4).
        A saved line is taken off by emptying its quantity, whatever its amount still says
        (STOCK-57)."""
        quantity, amount = quantity_box(row.id), amount_box(row.id)
        how_many, how_much = cleaned.get(quantity), cleaned.get(amount)
        if how_many is None:
            if how_much is not None and not self._was_there(row) and quantity not in self.errors:
                self.add_error(quantity, _("Type how many came."))
            return
        if problem := unit_problem(row.product.unit, how_many):
            self.add_error(quantity, problem)
        if how_much is None and amount not in self.errors:
            self.add_error(amount, _("Type its amount. 0 is free goods."))

    def _refuse_goods(self, box, why):
        """Says why goods cannot move, beside their quantity. It can be read all the same, so the
        page still counts that line in its sum and its prices."""
        how_many = self.cleaned_data.get(box)
        self.add_error(box, why)
        if box is not None:
            self.cleaned_data[box] = how_many

    def _nothing_left(self):
        if self.purchase is None:
            return NO_GOODS
        return _("A purchase keeps at least one product. To take off its last one, delete it.")

    def _figures_in(self, row):
        """How many and how much a row's two boxes hold, None for one that is empty or cannot be
        read: as they were typed, or as a change's page opens on its saved line."""
        if self.is_bound:
            boxes = quantity_box(row.id), amount_box(row.id)
            return tuple(self.cleaned_data.get(box) for box in boxes)
        return (None, None) if row.line is None else (row.line.quantity, row.line.amount)

    def typed_rows(self):
        """Each row with both its boxes filled, and its line: all of a valid form's, and while it is
        typed those that can be read already. The saved lines come first and the new ones after
        them, as the purchase keeps them, wherever a new row stands on the page: so a change that is
        sent twice reads the same (STOCK-29)."""
        found = []
        for row in self.rows:
            quantity, amount = self._figures_in(row)
            if quantity is not None and amount is not None:
                key = row.line.pk if row.line is not None else None
                found.append((row, TypedLine(row.product.pk, quantity, amount, key)))
        return sorted(found, key=lambda one: one[0].line is None)

    def lines(self):
        """The lines of those rows, as they were typed."""
        return [line for _row, line in self.typed_rows()]

    def typed(self):
        """What was typed, once it is valid, for the service."""
        return self._typed_with(self.lines())

    def typed_so_far(self):
        """The same while it is still typed, for what the page asks at its own places (STOCK-37):
        what cannot be read yet is missing, and a row counts as soon as its quantity is there."""
        lines = []
        for row in self.rows:
            how_many, how_much = self._figures_in(row)
            if how_many is not None:
                key = row.line.pk if row.line is not None else None
                lines.append(TypedLine(row.product.pk, how_many, how_much or Decimal("0"), key))
        return self._typed_with(lines)

    def _typed_with(self, lines):
        def read(box):
            return self.cleaned_data.get(box) if self.is_bound else self[box].initial

        return TypedPurchase(
            bill_date=read("bill_date"),
            total=read("total"),
            lines=tuple(lines),
            bill_number=read("bill_number") or "",
        )

    def changed(self):
        """The boxes this person changed since the page opened: what the service may change
        (STOCK-29), with "lines" for any quantity, amount or row."""
        found = {"bill_number", "bill_date", "total"} & set(self.changed_data)
        if any(box.startswith(("quantity-", "amount-")) for box in self.changed_data):
            found.add("lines")
        return found

    def answers(self):
        """What the page was answered with at its own places, and what the card about the total was,
        nothing of that one when this send is the page's own (STOCK-37)."""
        answers = Answers(
            another=key_sent(self.data, ANOTHER_BILL),
            said=self._said_of_counts(),
            reopened=self.is_reopened,
        )
        if "answered" not in self.data:
            return answers
        return replace(
            answers,
            asked=self.data.get("asked", ""),
            gst=self.cleaned_data.get("gst"),
            why=self.data.get("why", ""),
        )

    def _said_of_counts(self):
        """What was picked about each product's goods, with the question it was picked under
        (STOCK-11). A product whose question was not on the page has none. An answer that stood
        there already, and that nobody touched, is not this person's: someone else may have put it
        right meanwhile (STOCK-29, ADR-0030)."""
        found = {}
        for product in dict.fromkeys(row.product.pk for row in self.rows):
            picked, about, was = (self.data.get(box) for box in count_boxes(product))
            if about is not None:
                is_picked = picked in Came.values and picked != was
                found[product] = Said(picked if is_picked else "", about)
        return found

    @property
    def is_reopened(self):
        """Whether this person opened the question of the figures under the lines again, with Put it
        right, or answers the card that opened (STOCK-28)."""
        if self.purchase is None:
            return False
        return "reopened" in self.data or (self.answers_card and "still_reopened" in self.data)

    @property
    def why(self):
        """Why it changes: as the card that opened its figures again was answered, or in the page's
        own box (STOCK-28). "" while that box is empty, or refused."""
        box = "card_reason" if "card_reason" in self.fields else "reason"
        return self.cleaned_data.get(box, "")

    def open_on_card(self, box, value):
        """Puts one of the card's boxes on it, holding what it starts with, unless a person typed
        there already."""
        if box not in self.fields:
            self.fields[box] = copy.deepcopy(self.base_fields[box])
            self.data = self.data.copy()
            self.data[box] = value

    def refuse(self, refusal):
        """Shows why the service refused, beside the box it is about: why it changes is the card's
        own box while that is open (STOCK-28)."""
        if "card_reason" in self.fields and "reason" in getattr(refusal, "error_dict", {}):
            self.add_error("card_reason", refusal.error_dict["reason"])
        else:
            refuse(self, refusal)

    def refuse_product(self, product, why):
        """Shows why a product's goods cannot move, beside the quantity this person typed for it."""
        boxes = [quantity_box(row.id) for row in self.rows if row.product.pk == product.pk]
        changed = [box for box in boxes if box in self.changed_data]
        self._refuse_goods((changed or boxes or [None])[0], why)

    def _answer_kept(self, product):
        """What was picked about a product's goods, as the boxes that send it, while its question is
        away: its quantity, or the bill's date, is typed again and cannot be read. When the same one
        comes back, so does its answer (STOCK-37)."""
        if (said := self._said_of_counts().get(product)) is None or not said.came:
            return {}
        return {box: self.data.get(box, "") for box in count_boxes(product)}

    def goods(self, prices=None, counts=()):
        """Each row as the page shows it: its two boxes, what stands beside them (STOCK-23,
        STOCK-63), and under the last row of its product what a count asks (STOCK-11), or what was
        answered there while the question is away. `prices` says what one costs on this bill, by the
        row's id, for each row with both its figures, and `counts` are the questions."""
        prices, asks = prices or {}, {}
        last_of = {row.product.pk: row.id for row in self.rows}
        for question in counts:
            asks[last_of[question.product.pk]] = question
        kept = {
            row: self._answer_kept(product) for product, row in last_of.items() if row not in asks
        }
        found = []
        for row in self.rows:
            quantity, amount = self[quantity_box(row.id)], self[amount_box(row.id)]
            how_many, how_much = self._figures_in(row)
            said = LinePrice(
                row.product,
                how_many,
                prices.get(row.id),
                row.last,
                row.here,
                amount_is_empty=not str(amount.value() or "").strip(),
                is_free=how_many is not None and how_much == 0,
            )
            found.append((row, quantity, amount, said, asks.get(row.id), kept.get(row.id)))
        return found
