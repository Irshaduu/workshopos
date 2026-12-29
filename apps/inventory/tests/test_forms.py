"""What is typed about a product, a category and a count (apps/inventory/forms.py,
docs/rules/stock.md)."""

import re
from decimal import Decimal

import pytest
from django.http import QueryDict

from apps.inventory.forms import CategoryForm, CountForm, ProductForm, StockSearchForm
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


def options_of(box):
    """The words of a list, in their order."""
    return re.findall(r"<option[^>]*>\s*([^<]+?)\s*</option>", str(box))


def test_stock_1_a_new_product_starts_with_its_category_and_no_unit_chosen():
    form = ProductForm(may_price=True)

    assert list(form.fields) == ["category", "name", "unit", "usually_kept", "selling_price"]
    assert boxes_with_the_keyboard(form) == ["category"]
    # kg, as beside a quantity, so a unit has one word (STOCK-4).
    assert options_of(form["unit"]) == ["Choose", "piece", "litre", "kg", "metre"]
    assert '<option value="" selected' in str(form["unit"])
    # The categories there are, offered as the box is typed (STOCK-2).
    assert 'list="product-categories"' in str(form["category"])


def test_stock_1_nothing_says_a_unit_until_one_is_chosen():
    form = ProductForm(may_price=True)

    assert (form.unit_word, form.per_unit) == ("", "")
    assert form.usually_pays == "What a customer usually pays for one."


@pytest.mark.parametrize(
    ("unit", "word", "per_unit", "usually_pays"),
    [
        (
            "piece",
            "piece",
            "per piece",
            "What a customer usually pays for 1 piece, often the MRP.",
        ),
        (
            "litre",
            "litre",
            "per litre",
            "What a customer usually pays for 1 litre, not for the whole can.",
        ),
        ("kilogram", "kg", "per kg", "What a customer usually pays for 1 kg."),
        ("metre", "metre", "per metre", "What a customer usually pays for 1 metre."),
    ],
)
def test_stock_4_and_50_the_boxes_say_the_unit_chosen_and_only_what_is_true_for_it(
    unit, word, per_unit, usually_pays
):
    form = product_card(unit=unit, usually_kept="ten")

    assert (form.unit_word, form.per_unit, form.usually_pays) == (word, per_unit, usually_pays)
    # The page's script gets the same words from the list itself.
    (option,) = re.findall(rf'<option value="{unit}"[^>]*>', str(form["unit"]))
    assert f'data-per-unit="{per_unit}"' in option
    assert f'data-usually-pays="{usually_pays}"' in option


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
        ("unit", "", "Choose its unit."),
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
    assert (form.unit_word, form.per_unit) == ("piece", "per piece")


def test_stock_1_with_no_unit_chosen_only_that_is_said():
    """Not that 2.5 is no whole number: nobody said yet that they are pieces."""
    assert product_card(unit="", usually_kept="2.5").errors.keys() == {"unit"}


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
    # It has a unit, so there is nothing to choose first.
    assert options_of(form["unit"]) == ["piece", "litre", "kg", "metre"]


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


def a_shelf(unit=Unit.LITRE, number=10):
    return OnTheShelf(ProductFactory(unit=unit), D(number))


def count(shelf, counted, said="10.00", reason=""):
    """A send of a count's card: its box, what the system said beside it as it opened, and why."""
    sent = QueryDict(mutable=True)
    sent.update({"counted": counted, "said": said, "reason": reason})
    return CountForm(sent, shelf=shelf)


@pytest.mark.django_db
@pytest.mark.parametrize("counted", ["9.5", "0", " 12 "])
def test_stock_9_the_number_counted_goes_with_what_the_system_said_and_0_is_a_count(counted):
    shelf = a_shelf()
    form = count(shelf, counted)

    assert form.is_valid()
    assert form.typed() == TypedCount(shelf.product.pk, D(counted.strip()), D(10))


@pytest.mark.django_db
@pytest.mark.parametrize("said", ["", "ten", "9999999999999", "1.555", None])
def test_stock_12_a_send_that_does_not_say_what_the_system_said_says_nothing(said):
    shelf = a_shelf()
    form = count(shelf, "9", said or "")
    if said is None:
        del form.data["said"]

    assert form.is_valid()
    assert form.typed() == TypedCount(shelf.product.pk, D(9), None)


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("unit", "counted", "words"),
    [
        (Unit.LITRE, "", "Type how many are really there."),
        (Unit.LITRE, "ten", "Type the quantity in numbers, like 4 or 6.5."),
        (Unit.LITRE, "-1", "A quantity cannot be below zero."),
        (Unit.PIECE, "1.5", WHOLE),
    ],
)
def test_stock_4_and_9_a_wrong_count_says_so_beside_its_box(unit, counted, words):
    form = count(a_shelf(unit), counted)

    assert form.errors == {"counted": [words]}


@pytest.mark.django_db
def test_stock_12_a_card_that_comes_back_empties_its_box_and_keeps_why():
    form = count(a_shelf(), "9", reason="Spilled")

    again = form.count_again()

    assert (again["counted"].value(), again["reason"].value()) == ("", "Spilled")
    assert again.errors == {
        "counted": ["Its number moved while you were counting. Count it again."]
    }
    # Its own words, never the next card's.
    assert count(a_shelf(), "").errors["counted"] == ["Type how many are really there."]


@pytest.mark.django_db
def test_stock_9_the_box_takes_the_keyboard_and_asks_as_it_is_typed():
    shelf = a_shelf()

    box = str(CountForm(shelf=shelf)["counted"])

    assert " autofocus" in box
    assert 'inputmode="decimal"' in box
    assert f'hx-get="/stock/{shelf.product.pk}/difference/"' in box


def test_stock_53_a_search_takes_the_longest_name_with_its_category():
    assert StockSearchForm({"search": f"{'n' * 100} {'c' * 100}"}).is_valid()
    assert not StockSearchForm({"search": "n" * 202}).is_valid()
