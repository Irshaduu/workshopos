"""Checks what was typed about a product, a category and a count (ADR-0005, docs/rules/stock.md).

A product's card holds only what its person's role may change: the selling price has a permission of
its own (STOCK-50, ROLE-13).
"""

import uuid
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from apps.core.forms import ListSearchForm, WordsField, text_box
from apps.core.money import MoneyFormField
from apps.core.quantity import QuantityFormField
from apps.core.text import kept_as_typed
from apps.inventory.models import (
    NAME_MAX_LENGTH,
    NUMBER_DIGITS,
    PRICE_ABOVE_ZERO,
    REASON_MAX_LENGTH,
    TYPE_A_CATEGORY,
    TYPE_A_NAME,
    Category,
    Unit,
    unit_problem,
)
from apps.inventory.selectors import TypedCount, categories_with_products


class StockSearchForm(ListSearchForm):
    """The Stock list's search (STOCK-53), which finds as the person types."""

    page, part, progress = "inventory:stock_list", "stock-body", "stock-progress"
    box_hint = _("Search product or category")
    box_name = _("Search the stock")
    # A product's name and its category, with a space between them.
    longest = 2 * NAME_MAX_LENGTH + 1


# ---------------------------------------------------------------------------------------
# A product and a category (STOCK-1 to STOCK-6, STOCK-54)
# ---------------------------------------------------------------------------------------


class ProductForm(forms.Form):
    """New product's card, and Edit product's when it is given the product (STOCK-1, STOCK-54).

    Each box of Edit product keeps the value its card opened with, in a hidden opening value, so
    changes() gives only what this person changed (ADR-0030). It has no unit once the product has
    moved, because its old numbers would change their meaning (STOCK-4), and no selling price for a
    role that may not type one (STOCK-50). The name's two rules this form cannot check, that it is
    free and that no other category has it, come from the service.
    """

    category = WordsField(
        label=_("Category"),
        max_length=NAME_MAX_LENGTH,
        error_messages={"required": TYPE_A_CATEGORY},
        help_text=_("What the customer's bill prints, like Engine oil."),
        # The categories there are, offered as the box is typed. A new one is just typed.
        widget=text_box(autocapitalize="sentences", list="product-categories"),
    )
    name = WordsField(
        label=_("Name"),
        max_length=NAME_MAX_LENGTH,
        error_messages={"required": TYPE_A_NAME},
        help_text=_("The brand and the kind, like 5W-30 Castrol Edge."),
        widget=text_box(spellcheck="false"),
    )
    unit = forms.ChoiceField(
        label=_("Unit"),
        choices=Unit,
        initial=Unit.PIECE,
        widget=forms.Select(attrs={"class": "field__input"}),
    )
    usually_kept = QuantityFormField(
        label=_("Usually kept"),
        help_text=_("How many when the shelf is full. Low stock is measured from it."),
    )
    selling_price = MoneyFormField(
        label=_("Selling price"),
        required=False,
        is_per_unit=True,
        error_messages={"min_value": PRICE_ABOVE_ZERO},
        # The MRP on a can is the whole can's, and oil is kept in litres (STOCK-4).
        help_text=_(
            "What a customer usually pays for one, often the MRP. For oil kept in litres, type the "
            "price of 1 litre, not of the can. Leave it empty if it is never sold."
        ),
    )

    def __init__(self, *args, may_price, product=None, unit_is_fixed=False, **kwargs):
        kwargs.setdefault("auto_id", "product-%s")
        super().__init__(*args, **kwargs)
        self.product = product
        if unit_is_fixed:
            del self.fields["unit"]
        if not may_price:
            # Left out, never hidden: a price sent by hand is not even read (ROLE-13).
            del self.fields["selling_price"]
        if product is None:
            # New product starts with its category.
            self.fields["category"].widget.attrs["autofocus"] = True
        else:
            for name, field in self.fields.items():
                value = getattr(product, name)
                field.initial = value.name if name == "category" else value
                field.show_hidden_initial = True
        for box in {"usually_kept", "selling_price"} & self.fields.keys():
            self.fields[box].widget.attrs.update(
                {"class": "field__input num", "autocomplete": "off"}
            )

    @property
    def unit_now(self):
        """The unit the boxes stand in: the one typed, or the product's when it has no box."""
        if "unit" not in self.fields:
            return self.product.unit
        return self.cleaned_data.get("unit", Unit.PIECE)

    def clean(self):
        cleaned = super().clean()
        kept = cleaned.get("usually_kept")
        if kept is not None and (problem := unit_problem(self.unit_now, kept)):
            self.add_error("usually_kept", problem)
        return cleaned

    def holds(self, product):
        """Whether these boxes say just what this product has, so a send under its key is a double
        tap (STOCK-6). A box nobody can read says nothing it has."""
        self.is_valid()
        typed = self.cleaned_data
        category = kept_as_typed(typed.get("category", "")).lower()
        return category == product.category.name.lower() and all(
            box in typed and typed[box] == getattr(product, box)
            for box in self.fields
            if box != "category"
        )

    def changes(self):
        """The boxes this person changed since the card opened, as they are kept (STOCK-54)."""
        return {name: self.cleaned_data[name] for name in self.changed_data}


def product_form(user, *args, **kwargs):
    """A product's card with the boxes this person's role may change, chosen by a permission
    (STOCK-50, ROLE-13)."""
    return ProductForm(*args, may_price=user.has_perm("inventory.save_selling_price"), **kwargs)


class CategoryForm(forms.Form):
    """Change a category (STOCK-2): which one, and its new name, for every product in it."""

    category = forms.ModelChoiceField(
        label=_("Category"),
        queryset=Category.objects.none(),
        empty_label=_("Choose"),
        error_messages={
            "required": _("Choose a category."),
            "invalid_choice": _("This category is no longer there. Choose another."),
        },
        widget=forms.Select(attrs={"class": "field__input"}),
    )
    name = WordsField(
        label=_("New name"),
        max_length=NAME_MAX_LENGTH,
        error_messages={"required": TYPE_A_CATEGORY},
        help_text=_("What the customer's bill prints, for every product in it."),
        widget=text_box(autocapitalize="sentences"),
    )

    def __init__(self, *args, workshop, **kwargs):
        kwargs.setdefault("auto_id", "category-%s")
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = categories_with_products(workshop)
        self.fields["category"].widget.attrs["autofocus"] = True


# ---------------------------------------------------------------------------------------
# A count (STOCK-9 to STOCK-12)
# ---------------------------------------------------------------------------------------


def counted_box(product_key):
    """The name of a product's box on a count."""
    return f"counted-{product_key}"


def said_box(product_key):
    """The name of what the system said beside it as the page opened (STOCK-12)."""
    return f"said-{product_key}"


def keys_of_boxes(data):
    """The products whose boxes a send holds, so the page can come back with just those, wherever
    they stand on the list by now. A name that holds no key is none of ours."""
    keys = []
    for name in data:
        if name.startswith("said-"):
            try:
                keys.append(uuid.UUID(name.removeprefix("said-")))
            except ValueError:
                continue
    return keys


def asks_the_difference(product_key):
    """What makes the box of a count's card ask the server what its number would change, 300 ms
    after the last key, as a list's search does (STOCK-9, ADR-0016)."""
    return {
        "hx-get": reverse("inventory:count_difference", kwargs={"key": product_key}),
        "hx-trigger": "input changed delay:300ms",
        "hx-target": "#count-difference",
        "hx-swap": "innerHTML",
        "hx-sync": "this:replace",
    }


class CountForm(forms.Form):
    """The boxes of a count: one for each product on the page, where only the ones filled are saved,
    and one reason for all that differ (STOCK-9). Each box comes back beside what the system said as
    the page opened, so a number that moved since is never counted over (STOCK-12). The card of one
    product (`alone`) takes the keyboard, and says what its number would change as it is typed."""

    reason = WordsField(
        label=_("Why is the count different?"),
        required=False,
        max_length=REASON_MAX_LENGTH,
        help_text=_("One reason for all that differ, like used in the workshop."),
        widget=text_box(),
    )

    def __init__(self, *args, rows, alone=False, **kwargs):
        kwargs.setdefault("auto_id", "count-%s")
        super().__init__(*args, **kwargs)
        self.rows, self.alone = list(rows), alone
        if alone:
            self.fields["reason"].help_text = _("Like spilled, or used in the workshop.")
        for row in self.rows:
            key = row.product.pk
            attrs = {
                "class": "field__input num",
                "inputmode": "decimal",
                "autocomplete": "off",
                # Nothing to read, but it lets the page's styles tell an empty box.
                "placeholder": " ",
            }
            if alone:
                attrs |= {"autofocus": True, **asks_the_difference(key)}
            self.fields[counted_box(key)] = QuantityFormField(
                label=row.product.name,
                allow_zero=True,
                required=False,
                widget=forms.TextInput(attrs=attrs),
            )

    def clean(self):
        cleaned = super().clean()
        for row in self.rows:
            box = counted_box(row.product.pk)
            counted = cleaned.get(box)
            if counted is None:
                continue
            if not row.product.is_active:
                self.add_error(box, _("It is turned off now, so it cannot be counted."))
            elif problem := unit_problem(row.product.unit, counted):
                self.add_error(box, problem)
        return cleaned

    def with_box(self, row):
        """A product's row with its own box, for the page to lay out."""
        return row, self[counted_box(row.product.pk)]

    def boxes(self):
        return [self.with_box(row) for row in self.rows]

    def typed(self):
        """The boxes that were filled, for the service, once the form is valid."""
        return [
            TypedCount(row.product.pk, counted, self._said(row.product.pk))
            for row in self.rows
            if (counted := self.cleaned_data.get(counted_box(row.product.pk))) is not None
        ]

    def count_again(self, moved):
        """The same boxes for a page that comes back because the number of some products moved while
        it was open (STOCK-12): theirs are empty, and say so, and every other keeps what was
        typed."""
        data = self.data.copy()
        for product in moved:
            data[counted_box(product.pk)] = ""
        again = CountForm(data, rows=self.rows, alone=self.alone)
        for product in moved:
            again.add_error(
                counted_box(product.pk),
                _("Its number moved while you were counting. Count it again."),
            )
        return again

    def _said(self, product_key):
        """What the system said as the page opened; None when the send does not hold a number there,
        so it never matches the number now."""
        box = forms.DecimalField(max_digits=NUMBER_DIGITS, decimal_places=2)
        try:
            return Decimal(box.clean(self.data.get(said_box(product_key), "")))
        except ValidationError:
            return None
