"""What is typed about a product, a category and a count (apps/inventory/forms.py,
docs/rules/stock.md)."""

import uuid
from decimal import Decimal

import pytest

from apps.inventory.forms import (
    CategoryForm,
    CountForm,
    ProductForm,
    StockSearchForm,
    counted_box,
    keys_of_boxes,
    said_box,
)
from apps.inventory.models import Unit
from apps.inventory.selectors import OnTheShelf, TypedCount
from apps.inventory.tests.factories import CategoryFactory, ProductFactory
from apps.workshops.tests.factories import WorkshopFactory

D = Decimal
WHOLE = "A piece is a whole number, like 4."


def boxes_with_the_keyboard(form):
    return [name for name in form.fields if " autofocus" in str(form[name])]


# A product's card.


def product_card(**typed):
    right = {
        "category": "Engine oil",
        "name": "5W-30 Castrol Edge",
        "unit": "litre",
        "usually_kept": "60",
        "selling_price": "",
    }
    return ProductForm(right | typed, may_price=True)


def test_stock_1_a_new_product_starts_with_its_category_and_its_unit_at_piece():
    form = ProductForm(may_price=True)

    assert list(form.fields) == ["category", "name", "unit", "usually_kept", "selling_price"]
    assert boxes_with_the_keyboard(form) == ["category"]
    assert '<option value="piece" selected>' in str(form["unit"])
    # The categories there are, offered as the box is typed (STOCK-2).
    assert 'list="product-categories"' in str(form["category"])


def test_stock_1_what_is_typed_is_read_as_it_is_kept():
    form = product_card(category=" Engine  oil ", usually_kept="6.5")

    assert form.is_valid()
    assert form.cleaned_data == {
        "category": "Engine oil",
        "name": "5W-30 Castrol Edge",
        "unit": "litre",
        "usually_kept": D("6.5"),
        "selling_price": None,
    }


@pytest.mark.parametrize(
    ("box", "typed", "words"),
    [
        ("category", " ", "Type a category."),
        ("name", "", "Type a name."),
        ("usually_kept", "", "Type a quantity."),
        ("usually_kept", "0", "Type a quantity above zero."),
        ("usually_kept", "1,000", "Type the quantity in numbers, like 4 or 6.5."),
        ("unit", "gallon", "Select a valid choice. gallon is not one of the available choices."),
        ("name", "x" * 101, "Ensure this value has at most 100 characters (it has 101)."),
        # A thing given free stays empty: a 0 is typed on the job card, on purpose (SETTLE-55).
        ("selling_price", "0", "Type an amount above zero, or leave it empty."),
        ("selling_price", "-5", "Type an amount above zero, or leave it empty."),
        (
            "selling_price",
            "1,500",
            "Type the amount in numbers, like 2950.50, with no commas.",
        ),
    ],
)
def test_stock_1_and_50_each_box_says_what_is_wrong_beside_it(box, typed, words):
    form = product_card(**{box: typed})

    assert not form.is_valid()
    assert form.errors[box] == [words]


@pytest.mark.django_db
def test_stock_4_half_a_piece_is_never_kept():
    assert product_card(unit="piece", usually_kept="2.5").errors["usually_kept"] == [WHOLE]
    assert product_card(unit="metre", usually_kept="2.5").is_valid()

    # The unit of a product that has moved has no box, and it still counts.
    filters = ProductFactory(unit=Unit.PIECE, usually_kept=4)
    typed = {"category": filters.category.name, "name": filters.name, "usually_kept": "4.5"}
    form = ProductForm(typed, product=filters, unit_is_fixed=True, may_price=False)
    assert form.errors["usually_kept"] == [WHOLE]


@pytest.mark.django_db
def test_stock_54_edit_product_gives_only_what_this_person_changed():
    oil = ProductFactory(
        name="5W-30 Castrol Edge", usually_kept=D("60.00"), selling_price=D("1500.00")
    )
    form = ProductForm(product=oil, may_price=True)
    # Each box beside the value its card opened with (ADR-0030).
    opened = {form[name].html_initial_name: form[name].value() for name in form.fields}
    boxes = {name: form[name].value() for name in form.fields}

    def sent(**typed):
        form = ProductForm(opened | boxes | typed, product=oil, may_price=True)
        assert form.is_valid()
        return form.changes()

    assert sent() == {}
    assert sent(usually_kept="80") == {"usually_kept": 80}
    assert sent(selling_price="1600") == {"selling_price": 1600}
    # Emptied on purpose, it has no selling price any more.
    assert sent(selling_price="") == {"selling_price": None}
    assert boxes_with_the_keyboard(form) == []
    assert 'name="initial-usually_kept" value="60"' in str(form["usually_kept"])


@pytest.mark.django_db
def test_stock_4_a_product_that_has_moved_has_no_box_for_its_unit():
    form = ProductForm(product=ProductFactory(), unit_is_fixed=True, may_price=True)

    assert "unit" not in form.fields


@pytest.mark.django_db
@pytest.mark.parametrize("product", [None, {"selling_price": 1500}])
def test_stock_50_and_role_13_a_role_that_may_not_price_has_no_box_and_none_is_read(product):
    """Left out, never hidden: a price sent by hand is not even read."""
    oil = product and ProductFactory(**product)
    sent = {"category": "Engine oil", "name": "5W-30", "unit": "litre", "usually_kept": "60"}

    form = ProductForm(sent | {"selling_price": "1"}, product=oil, may_price=False)

    assert form.is_valid()
    assert "selling_price" not in form.cleaned_data
    assert "selling_price" not in str(form)


@pytest.mark.django_db
def test_stock_6_and_50_a_card_sent_again_is_a_double_tap_only_with_the_same_price():
    common = {"name": "5W-30 Castrol Edge", "usually_kept": 60}
    priced, unpriced = ProductFactory(selling_price=1500, **common), ProductFactory(**common)

    def holds(product, price):
        card = product_card(category=product.category.name.upper(), selling_price=price)
        return card.holds(product)

    assert holds(priced, "1500.00")
    assert not any(holds(priced, other) for other in ("1600", "", "abc"))
    assert holds(unpriced, "")
    assert not holds(unpriced, "1500")


# Change a category.


@pytest.mark.django_db
def test_stock_2_only_the_categories_of_this_workshop_that_hold_a_product_are_offered():
    workshop = WorkshopFactory()
    oil = ProductFactory(workshop=workshop).category
    empty, theirs = CategoryFactory(workshop=workshop), ProductFactory().category

    form = CategoryForm(workshop=workshop)
    assert list(form.fields["category"].queryset) == [oil]

    assert CategoryForm({"category": oil.pk, "name": "Gear oil"}, workshop=workshop).is_valid()
    for other in (empty, theirs):
        refused = CategoryForm({"category": other.pk, "name": "Gear oil"}, workshop=workshop)
        assert refused.errors["category"] == ["This category is no longer there. Choose another."]
    nothing = CategoryForm({"category": "", "name": ""}, workshop=workshop)
    assert nothing.errors == {"category": ["Choose a category."], "name": ["Type a category."]}


# A count.


@pytest.fixture
def rows(db):
    """Three products as the page has them: 10 litres of oil, 4 filters, and no grease."""
    workshop = WorkshopFactory()
    made = (("Oil", Unit.LITRE, 10), ("Filter", Unit.PIECE, 4), ("Grease", Unit.KILOGRAM, 0))
    return [
        OnTheShelf(ProductFactory(workshop=workshop, name=name, unit=unit), D(number))
        for name, unit, number in made
    ]


def sent(rows, *counted, reason=""):
    """A send of a count's page: each box, and what the system said beside it as it opened."""
    data = {"reason": reason}
    for row, number in zip(rows, counted, strict=True):
        data[counted_box(row.product.pk)] = number
        data[said_box(row.product.pk)] = f"{row.number}.00"
    return data


def test_stock_9_only_the_boxes_that_were_filled_are_typed_and_0_is_a_count(rows):
    form = CountForm(sent(rows, "9.5", "", "0"), rows=rows)

    assert form.is_valid()
    assert form.typed() == [
        TypedCount(rows[0].product.pk, D("9.5"), D(10)),
        TypedCount(rows[2].product.pk, D(0), D(0)),
    ]


@pytest.mark.parametrize("said", ["", "ten", "9999999999999", "1.555", None])
def test_stock_12_a_send_that_does_not_say_what_the_system_said_says_nothing(rows, said):
    data = sent(rows, "9", "", "")
    if said is None:
        del data[said_box(rows[0].product.pk)]
    else:
        data[said_box(rows[0].product.pk)] = said
    form = CountForm(data, rows=rows)

    assert form.is_valid()
    assert form.typed() == [TypedCount(rows[0].product.pk, D(9), None)]


def test_stock_9_a_wrong_count_says_so_beside_its_own_box(rows):
    rows[2].product.is_active = False
    form = CountForm(sent(rows, "ten", "1.5", "1"), rows=rows)

    assert not form.is_valid()
    assert [form.errors[counted_box(row.product.pk)] for row in rows] == [
        ["Type the quantity in numbers, like 4 or 6.5."],
        [WHOLE],
        ["It is turned off now, so it cannot be counted."],
    ]


def test_stock_12_a_page_that_comes_back_empties_only_the_box_whose_number_moved(rows):
    form = CountForm(sent(rows, "9", "3", ""), rows=rows)

    again = form.count_again([rows[0].product])

    oil, filters, grease = (again[counted_box(row.product.pk)] for row in rows)
    assert (oil.value(), filters.value(), grease.value()) == ("", "3", "")
    assert oil.errors == ["Its number moved while you were counting. Count it again."]
    assert not filters.errors


def test_stock_9_the_card_of_one_product_takes_the_keyboard_and_asks_as_it_is_typed(rows):
    key = rows[0].product.pk
    one = str(CountForm(rows=rows[:1], alone=True)[counted_box(key)])
    many = str(CountForm(rows=rows)[counted_box(key)])

    assert " autofocus" in one
    assert f'hx-get="/stock/{key}/difference/"' in one
    for attribute in (" autofocus", "hx-get"):
        assert attribute not in many
    for box in (one, many):
        assert 'inputmode="decimal"' in box
        # Nothing to read: it lets the page's styles tell an empty box.
        assert 'placeholder=" "' in box


def test_stock_12_a_page_that_comes_back_names_its_products_by_its_boxes():
    key = uuid.uuid7()

    assert keys_of_boxes({said_box(key): "1", "said-junk": "1", "reason": "", "said-": ""}) == [key]


def test_stock_53_a_search_takes_the_longest_name_with_its_category():
    assert StockSearchForm({"search": f"{'n' * 100} {'c' * 100}"}).is_valid()
    assert not StockSearchForm({"search": "n" * 202}).is_valid()
