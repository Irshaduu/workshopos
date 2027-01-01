"""Checks what was typed about a product, a category and a count (ADR-0005, docs/rules/stock.md).

A product's card holds only what its person's role may change: the selling price has a permission of
its own (STOCK-50, ROLE-13).
"""

from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from apps.core.forms import ListSearchForm, WordsField, names_box, text_box
from apps.core.money import MoneyFormField
from apps.core.quantity import QuantityFormField
from apps.core.text import kept_as_typed
from apps.inventory.models import (
    NAME_MAX_LENGTH,
    NUMBER_DIGITS,
    PER_UNIT,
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


#: The help of the selling price: what is true for the unit chosen, and for any while none is
#: (STOCK-50). The MRP on a can is the whole can's, and oil is kept in litres (STOCK-4).
USUALLY_PAYS = _("What a customer usually pays for one.")
USUALLY_PAYS_FOR = {
    Unit.PIECE: _("What a customer usually pays for 1 piece, often the MRP."),
    Unit.LITRE: _("What a customer usually pays for 1 litre, not for the whole can."),
    Unit.KILOGRAM: _("What a customer usually pays for 1 kg."),
    Unit.METRE: _("What a customer usually pays for 1 metre."),
}


class UnitBox(forms.Select):
    """The list of units. Each carries the words that the boxes beside it say once it is chosen, so
    the card's script only shows them (inventory/unit.js, STOCK-1)."""

    def create_option(self, name, value, *args, **kwargs):
        option = super().create_option(name, value, *args, **kwargs)
        option["attrs"] |= {
            "data-per-unit": PER_UNIT.get(value, ""),
            "data-usually-pays": USUALLY_PAYS_FOR.get(value, USUALLY_PAYS),
        }
        return option


class ProductForm(forms.Form):
    """New product's card, and Edit product's when it is given the product (STOCK-1, STOCK-54).

    Each box of Edit product keeps the value its card opened with, in a hidden opening value, so
    changes() gives only what this person changed (ADR-0030). A new product's unit opens with
    Choose, because one nobody looked at would be wrong for ever (STOCK-1). There is no box for it
    once the product has moved, because its old numbers would change their meaning (STOCK-4), and no
    selling price for a role that may not type one (STOCK-50). The name's two rules this form cannot
    check, that it is free and that no other product's looks like it, come from the service.
    """

    category = WordsField(
        label=_("Category"),
        max_length=NAME_MAX_LENGTH,
        error_messages={"required": TYPE_A_CATEGORY},
        help_text=_("What the customer's bill prints, like Engine oil."),
        # It offers the categories there are (NAME-25), and the ready names for a new one (NAME-27),
        # which may also just be typed.
        widget=names_box("inventory:category_names", autocapitalize="sentences"),
    )
    name = WordsField(
        label=_("Name"),
        max_length=NAME_MAX_LENGTH,
        error_messages={"required": TYPE_A_NAME},
        help_text=_(
            "The brand and the kind or size, like Castrol Edge 5W-30. For oil, leave out the can's "
            "size."
        ),
        widget=text_box(spellcheck="false"),
    )
    unit = forms.ChoiceField(
        label=_("Unit"),
        choices=[("", _("Choose")), *Unit.choices],
        error_messages={"required": _("Choose its unit.")},
        widget=UnitBox(attrs={"class": "field__input", "data-says-unit": True}),
    )
    usually_kept = QuantityFormField(
        label=_("Usually kept"),
        help_text=_("How many when the shelf is full. Low stock warns at a quarter."),
    )
    selling_price = MoneyFormField(
        label=_("Selling price"),
        required=False,
        error_messages={"min_value": PRICE_ABOVE_ZERO},
        # What the page says before it is for the unit chosen (usually_pays).
        help_text=_("Leave it empty if customers do not pay for it, like grease."),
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
            if "unit" in self.fields:
                # It has one, so there is nothing to choose first.
                self.fields["unit"].choices = Unit.choices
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
        """The unit the boxes stand in: the one chosen, or the product's own; None until one is."""
        unit = self["unit"].value() if "unit" in self.fields else self.product.unit
        return Unit(unit) if unit in Unit.values else None

    @property
    def unit_word(self):
        """What the chip beside how many are kept says: litre. Nothing until a unit is chosen."""
        return self.unit_now.label if self.unit_now else ""

    @property
    def per_unit(self):
        """What the chip beside the selling price says: per litre. Nothing until one is chosen."""
        return PER_UNIT.get(self.unit_now, "")

    @property
    def usually_pays(self):
        """What the selling price is, in the unit chosen (STOCK-50)."""
        return USUALLY_PAYS_FOR.get(self.unit_now, USUALLY_PAYS)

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


class CountForm(forms.Form):
    """The card that counts one product (STOCK-9): how many are really there, and why that is not
    what the system says, which the page asks only once it differs. It takes the keyboard, and as
    the number is typed it asks the server what that would change, 300 ms after the last key, as a
    list's search does (ADR-0016). It comes back beside what the system said as the card opened, so
    a number that moved since is never counted over (STOCK-12)."""

    counted = QuantityFormField(
        label=_("How many are really there?"),
        allow_zero=True,
        error_messages={"required": _("Type how many are really there.")},
    )
    reason = WordsField(
        label=_("Why is the count different?"),
        required=False,
        max_length=REASON_MAX_LENGTH,
        help_text=_("Like spilled, or used in the workshop."),
        widget=text_box(),
    )

    def __init__(self, *args, shelf, **kwargs):
        kwargs.setdefault("auto_id", "count-%s")
        super().__init__(*args, **kwargs)
        self.shelf = shelf
        self.fields["counted"].widget.attrs |= {
            "class": "field__input num",
            "autocomplete": "off",
            "autofocus": True,
            "hx-get": reverse("inventory:count_difference", kwargs={"key": shelf.product.pk}),
            "hx-trigger": "input changed delay:300ms",
            "hx-target": "#count-difference",
            "hx-swap": "innerHTML",
            "hx-sync": "this:replace",
        }

    def clean_counted(self):
        counted = self.cleaned_data["counted"]
        if problem := unit_problem(self.shelf.product.unit, counted):
            raise ValidationError(problem)
        return counted

    def typed(self):
        """The count for the service, once the form is valid."""
        return TypedCount(self.shelf.product.pk, self.cleaned_data["counted"], self._said())

    def count_again(self):
        """The same card for a product whose number moved while it was open (STOCK-12): its box is
        empty, and says why, and the reason stays as it was typed."""
        data = self.data.copy()
        data["counted"] = ""
        again = CountForm(data, shelf=self.shelf)
        again.fields["counted"].error_messages["required"] = _(
            "Its number moved while you were counting. Count it again."
        )
        return again

    def _said(self):
        """What the system said as the card opened; None when the send does not hold a number there,
        so it never matches the number now."""
        box = forms.DecimalField(max_digits=NUMBER_DIGITS, decimal_places=2)
        try:
            return Decimal(box.clean(self.data.get("said", "")))
        except ValidationError:
            return None
