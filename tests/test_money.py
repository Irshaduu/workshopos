"""Every money column has the one size and its check, and every box is right (ADR-0029)."""

from decimal import Decimal

import pytest
from django import forms
from django.db import models
from django.db.models.functions import Round
from django.test.utils import isolate_apps
from test_queries import form_classes

from apps.core.models import BaseModel
from apps.core.money import DECIMAL_PLACES, MAX_DIGITS, MoneyField, MoneyFormField
from apps.core.quantity import QuantityFormField

#: Decimal columns that are not money, and why.
NOT_MONEY = {
    "billing.BillLine.quantity": "how many of a part its bill charged for (SETTLE-74)",
    "inventory.Product.usually_kept": "how many are usually kept, like 20 litres (STOCK-1)",
    "inventory.StockMovement.quantity": "how many came in, were used or were counted (STOCK-7)",
    "inventory.StockMovement.said": "how many the system said before a count (STOCK-12)",
    "suppliers.ShopPart.quantity": "how many of a part, or how much, like 6.5 litres (SHOP-21)",
}
#: The decimal boxes: a box of any other kind reads 2_95 as 295, as Django's own does. Each has
#: its own tests of what it refuses.
STRICT_BOXES = (MoneyFormField, QuantityFormField)

A_NUMBER_BOX = "a number box: use a text box with inputmode (CONTRIBUTING.md)"
NOT_MONEY_BOX = "a decimal box that is not one of STRICT_BOXES, so it reads 2_95 as 295"
AN_OLD_DAY = "a day box the browser fills in again after Back: give it autocomplete off"
A_BROWSER_LIST = "the browser's own list, which a phone shows above its keyboard: use names_box()"
A_FLOAT = "a float column: money is a Decimal, and a float cannot hold paise exactly"
NOT_MONEY_FIELD = (
    "not a MoneyField. A decimal column that is not money, like a quantity, goes on this "
    "test's NOT_MONEY list, with why"
)
NOT_ROUNDED = (
    "a money column PostgreSQL works out, with no Round(..., 2) around it: it would round by "
    "itself, and nobody would see the rule (ADR-0029, ADR-0044)"
)
NOT_THE_SIZE = "not the one size: leave out max_digits and decimal_places"
REFUSES_EMPTY = (
    "its box may be left empty, which means 0, and this column refuses 0: "
    "add allow_zero=True, or null=True"
)
ABOVE_ZERO_CHECK = (
    "add to its Meta: models.CheckConstraint(condition=models.Q(amount__gt=0), name=...)"
)
NOT_NEGATIVE_CHECK = (
    "add to its Meta: models.CheckConstraint(condition=models.Q(amount__gte=0), name=...)"
)


def money_problems(model):
    """What is wrong with a model's number columns, by column. Empty when all is right."""
    return {
        field.name: problem
        for field in model._meta.concrete_fields
        if f"{model._meta.label}.{field.name}" not in NOT_MONEY
        and (problem := column_problem(field))
    }


def column_problem(field):
    """What is wrong with one column, or None when it is right."""
    column = field.output_field if isinstance(field, models.GeneratedField) else field
    if isinstance(column, models.FloatField):
        return A_FLOAT
    if not isinstance(column, models.DecimalField):
        return None
    if not isinstance(column, MoneyField):
        return NOT_MONEY_FIELD
    if (column.max_digits, column.decimal_places) != (MAX_DIGITS, DECIMAL_PLACES):
        return NOT_THE_SIZE
    if column is not field and not rounds(field.expression):
        return NOT_ROUNDED
    if column.blank and not column.null and not column.allow_zero:
        return REFUSES_EMPTY
    return check_problem(field, column.allow_zero)


def rounds(expression):
    """Whether a worked-out column rounds on purpose, to money's own two decimals."""
    if not isinstance(expression, Round):
        return False
    _amount, places = expression.get_source_expressions()
    return places.value == DECIMAL_PLACES


def check_problem(field, allow_zero):
    """A money column's check in Meta must match its kind, so PostgreSQL has the same rule."""
    lookup = f"{field.name}__{'gte' if allow_zero else 'gt'}"
    checks = [
        constraint.condition
        for constraint in field.model._meta.constraints
        if isinstance(constraint, models.CheckConstraint)
    ]
    if models.Q(**{lookup: 0}) in checks:
        return None
    return f"add to its Meta: models.CheckConstraint(condition=models.Q({lookup}=0), name=...)"


def test_every_column_left_out_still_exists(our_models):
    columns = {
        f"{model._meta.label}.{field.name}"
        for model in our_models
        for field in model._meta.concrete_fields
    }

    assert NOT_MONEY.keys() <= columns


def test_every_money_column_in_our_apps_has_its_size_and_its_check(our_models):
    problems = {model._meta.label: money_problems(model) for model in our_models}

    assert {label: found for label, found in problems.items() if found} == {}


def planted_with(column, condition=None):
    """A model with this column and at most one check, with no table behind it."""

    class Planted(BaseModel):
        amount = column

        class Meta:
            app_label = "core"
            constraints = (
                [models.CheckConstraint(condition=condition, name="planted_check")]
                if condition
                else []
            )

    return Planted


def generated(output_field, expression=None):
    return models.GeneratedField(
        expression=expression or Round(models.F("id"), 2),
        output_field=output_field,
        db_persist=True,
    )


@isolate_apps("apps.core")
@pytest.mark.parametrize(
    ("column", "condition", "problem"),
    [
        pytest.param(MoneyField(), None, ABOVE_ZERO_CHECK, id="no check"),
        pytest.param(
            MoneyField(allow_zero=True), None, NOT_NEGATIVE_CHECK, id="a charge, no check"
        ),
        pytest.param(
            MoneyField(),
            models.Q(amount__gte=0),
            ABOVE_ZERO_CHECK,
            id="the check lets zero in, the column does not",
        ),
        pytest.param(
            MoneyField(allow_zero=True),
            models.Q(amount__gt=0),
            NOT_NEGATIVE_CHECK,
            id="the check refuses zero, the column does not",
        ),
        pytest.param(
            MoneyField(allow_zero=True),
            models.Q(other__gte=0),
            NOT_NEGATIVE_CHECK,
            id="the check is about another column",
        ),
        pytest.param(
            MoneyField(max_digits=10),
            models.Q(amount__gt=0),
            NOT_THE_SIZE,
            id="another size",
        ),
        pytest.param(
            MoneyField(blank=True, default=Decimal("0")),
            models.Q(amount__gt=0),
            REFUSES_EMPTY,
            id="an empty box means 0, and the column refuses 0",
        ),
        pytest.param(
            models.DecimalField(max_digits=12, decimal_places=2),
            None,
            NOT_MONEY_FIELD,
            id="a plain decimal column",
        ),
        pytest.param(models.FloatField(), None, A_FLOAT, id="a float column"),
        pytest.param(generated(models.FloatField()), None, A_FLOAT, id="a generated float column"),
        pytest.param(
            generated(models.DecimalField(max_digits=20, decimal_places=4)),
            None,
            NOT_MONEY_FIELD,
            id="a generated plain decimal column",
        ),
        pytest.param(generated(MoneyField()), None, ABOVE_ZERO_CHECK, id="generated, no check"),
        pytest.param(
            generated(MoneyField(), models.F("id")),
            models.Q(amount__gt=0),
            NOT_ROUNDED,
            id="generated, with no rounding",
        ),
        pytest.param(
            generated(MoneyField(), Round(models.F("id"))),
            models.Q(amount__gt=0),
            NOT_ROUNDED,
            id="generated, rounded to a whole rupee",
        ),
    ],
)
def test_a_wrong_column_is_caught(column, condition, problem):
    assert money_problems(planted_with(column, condition)) == {"amount": problem}


@isolate_apps("apps.core")
@pytest.mark.parametrize(
    ("column", "condition"),
    [
        pytest.param(MoneyField(), models.Q(amount__gt=0), id="money that moved"),
        pytest.param(MoneyField(allow_zero=True), models.Q(amount__gte=0), id="a charge"),
        pytest.param(
            MoneyField(allow_zero=True, blank=True, default=Decimal("0")),
            models.Q(amount__gte=0),
            id="a charge whose box may be left empty",
        ),
        pytest.param(
            MoneyField(allow_zero=True, null=True, blank=True),
            models.Q(amount__gte=0),
            id="a price that may be empty",
        ),
        pytest.param(
            MoneyField(null=True, blank=True),
            models.Q(amount__gt=0),
            id="money that moved, not filled yet",
        ),
        pytest.param(
            MoneyField(allow_zero=True),
            models.Q(amount__gte=Decimal("0")),
            id="a check written with a Decimal",
        ),
        pytest.param(generated(MoneyField()), models.Q(amount__gt=0), id="generated, with a check"),
        pytest.param(models.IntegerField(), None, id="a whole number is not money"),
    ],
)
def test_a_right_column_passes(column, condition):
    assert money_problems(planted_with(column, condition)) == {}


def box_problem(field):
    """What is wrong with one field on a form, or None when it is right."""
    if isinstance(field.widget, forms.NumberInput):
        return A_NUMBER_BOX
    if isinstance(field, forms.DecimalField) and not isinstance(field, STRICT_BOXES):
        return NOT_MONEY_BOX
    if "list" in field.widget.attrs:
        return A_BROWSER_LIST
    is_day_box = getattr(field.widget, "input_type", None) == "date"
    if is_day_box and field.widget.attrs.get("autocomplete") != "off":
        return AN_OLD_DAY
    return None


def test_every_box_for_a_number_a_day_or_a_name_on_a_form_is_right():
    found_forms = form_classes()
    # A floor, so a search that found nothing cannot pass for being clean.
    assert found_forms

    problems = {
        f"{form.__name__}.{name}": problem
        for form in found_forms
        for name, field in form.base_fields.items()
        if (problem := box_problem(field))
    }

    assert problems == {}


@pytest.mark.parametrize(
    ("box", "problem"),
    [
        pytest.param(forms.DecimalField(), A_NUMBER_BOX, id="Django's decimal box"),
        pytest.param(forms.IntegerField(), A_NUMBER_BOX, id="Django's whole number box"),
        pytest.param(
            forms.DecimalField(widget=forms.TextInput),
            NOT_MONEY_BOX,
            id="a decimal text box that is not the money box",
        ),
        pytest.param(
            forms.DateField(widget=forms.DateInput(attrs={"type": "date"})),
            AN_OLD_DAY,
            id="a day box that the browser may fill in",
        ),
        pytest.param(
            forms.CharField(widget=forms.TextInput(attrs={"list": "names"})),
            A_BROWSER_LIST,
            id="a box with the browser's own list (NAME-1)",
        ),
    ],
)
def test_a_wrong_box_is_caught(box, problem):
    assert box_problem(box) == problem


@pytest.mark.parametrize(
    "box",
    [
        pytest.param(MoneyFormField(), id="the money box"),
        pytest.param(QuantityFormField(), id="a quantity's box"),
        pytest.param(
            forms.IntegerField(widget=forms.TextInput(attrs={"inputmode": "numeric"})),
            id="a whole number in a text box",
        ),
        pytest.param(forms.CharField(), id="a box for words"),
        pytest.param(
            forms.DateField(widget=forms.DateInput(attrs={"type": "date", "autocomplete": "off"})),
            id="a day box",
        ),
        pytest.param(forms.DateField(), id="a day that only the server reads"),
    ],
)
def test_a_right_box_passes(box):
    assert box_problem(box) is None
