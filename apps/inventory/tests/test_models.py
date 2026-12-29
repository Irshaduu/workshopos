"""What PostgreSQL holds for a product, its category and its stock movements, and how a quantity is
said with its unit (docs/rules/stock.md, ADR-0046)."""

import uuid
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.core.tests.postgresql import refused_by_postgresql
from apps.inventory.models import Category, MovementKind, Product, StockMovement, Unit, with_unit
from apps.inventory.tests.factories import CategoryFactory, ProductFactory, StockMovementFactory
from apps.workshops.tests.factories import WorkshopFactory

#: An accented letter stored as one character, and as two.
ONE_LETTER = "Motul 8100 Synthèse"
TWO_LETTERS = "Motul 8100 Synthèse"


# A category and a product.


@pytest.mark.django_db
def test_stock_1_names_are_kept_as_typed_with_their_spaces_tidied():
    category = CategoryFactory.build(workshop=WorkshopFactory(), name="  Engine   oil ")
    product = ProductFactory.build(category=category, name=" 5W-30  Castrol Edge​")

    category.clean()
    product.clean()

    assert (category.name, product.name) == ("Engine oil", "5W-30 Castrol Edge")


@pytest.mark.django_db
@pytest.mark.parametrize("again", ["Engine oil", "ENGINE OIL"])
def test_stock_2_a_workshop_has_a_category_once_whatever_the_capitals(again):
    first = CategoryFactory(name="Engine oil")

    refused_by_postgresql(
        lambda: CategoryFactory(workshop=first.workshop, name=again), "category_name_once"
    )

    # Another workshop has its own.
    assert CategoryFactory(name=again).pk


@pytest.mark.django_db
def test_stock_3_a_category_has_a_name_once_whatever_the_capitals_and_a_turned_off_one_counts():
    first = ProductFactory(name="Mann W 712", is_active=False)
    common = {"workshop": first.workshop, "category": first.category}

    refused_by_postgresql(lambda: ProductFactory(name="MANN w 712", **common), "product_name_once")
    with pytest.raises(ValidationError) as refused:
        ProductFactory.build(name="mann W 712", **common).full_clean()
    assert refused.value.messages == [
        "This category already has a product with this name. If it is turned off, turn it on again."
    ]

    # Another category may hold it: the page asks first (STOCK-3).
    assert ProductFactory(workshop=first.workshop, name="Mann W 712").pk


@pytest.mark.django_db
def test_stock_3_a_letter_stored_in_two_ways_is_one_name():
    first = ProductFactory.build(workshop=WorkshopFactory(), category=None, name=TWO_LETTERS)

    first.clean()

    assert first.name == ONE_LETTER


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("values", "constraint"),
    [
        pytest.param({"name": " "}, "product_name_given", id="no name"),
        pytest.param({"unit": "box"}, "product_unit_known", id="a unit there is not"),
        pytest.param({"usually_kept": 0}, "usually_kept_above_zero", id="none usually kept"),
        pytest.param(
            {"unit": "piece", "usually_kept": Decimal("4.5")},
            "product_whole_pieces",
            id="half a piece usually kept",
        ),
    ],
)
def test_stock_1_postgresql_refuses_a_wrong_product(values, constraint):
    refused_by_postgresql(lambda: ProductFactory(**values), constraint)


@pytest.mark.django_db
def test_stock_1_postgresql_refuses_a_category_with_no_name():
    refused_by_postgresql(lambda: CategoryFactory(name=""), "category_name_given")


@pytest.mark.django_db
def test_stock_4_a_piece_is_a_whole_number_and_a_litre_is_not():
    category = CategoryFactory()
    common = {"workshop": category.workshop, "category": category, "usually_kept": Decimal("6.5")}

    ProductFactory.build(unit=Unit.LITRE, **common).full_clean()
    with pytest.raises(ValidationError) as refused:
        ProductFactory.build(unit=Unit.PIECE, **common).full_clean()

    assert refused.value.message_dict["usually_kept"] == ["A piece is a whole number, like 4."]


@pytest.mark.parametrize(
    ("quantity", "unit", "said"),
    [
        ("1", Unit.PIECE, "1 piece"),
        ("4", Unit.PIECE, "4 pieces"),
        ("0", Unit.PIECE, "0 pieces"),
        ("1", Unit.LITRE, "1 litre"),
        ("6.50", Unit.LITRE, "6.5 litres"),
        ("0.5", Unit.LITRE, "0.5 litres"),
        ("1250", Unit.LITRE, "1,250 litres"),
        ("-1", Unit.LITRE, "-1 litre"),
        ("-2", Unit.LITRE, "-2 litres"),
        ("1", Unit.KILOGRAM, "1 kg"),
        ("1.2", Unit.KILOGRAM, "1.2 kg"),
        ("1", Unit.METRE, "1 metre"),
        ("3", Unit.METRE, "3 metres"),
    ],
)
def test_stock_4_a_quantity_stands_with_its_unit(quantity, unit, said):
    assert with_unit(Decimal(quantity), unit) == said


def test_stock_4_every_unit_has_its_words():
    """One word in a box and on a new product's card, and one beside a price."""
    products = [Product(unit=unit) for unit in Unit]
    assert [(one.get_unit_display(), one.per_unit) for one in products] == [
        ("piece", "per piece"),
        ("litre", "per litre"),
        ("kg", "per kg"),
        ("metre", "per metre"),
    ]
    for unit in Unit:
        product = Product(unit=unit, usually_kept=Decimal("2"))
        assert product.units
        assert product.shown_usually.startswith("2 ")


@pytest.mark.django_db
def test_stock_1_a_product_is_never_saved_with_a_unit_nobody_chose():
    common = {"workshop": WorkshopFactory(), "name": "5W-30", "usually_kept": 20}
    common["category"] = CategoryFactory(workshop=common["workshop"])

    with pytest.raises(ValidationError) as refused:
        Product(**common).full_clean()

    assert refused.value.message_dict == {"unit": ["This field cannot be blank."]}
    refused_by_postgresql(lambda: Product(**common).save(), "product_unit_known")


# A stock movement.


@pytest.mark.django_db
@pytest.mark.parametrize(
    "values",
    [
        pytest.param({}, id="goods that came in, with their cost"),
        pytest.param({"cost": 0}, id="free goods"),
        pytest.param({"used": True}, id="a use"),
        pytest.param({"counted": True}, id="a count that agrees needs no reason"),
        pytest.param({"counted": True, "quantity": 0}, id="an empty shelf, counted"),
        pytest.param(
            {"counted": True, "quantity": 8, "said": Decimal("-2"), "reason": "First count"},
            id="a count that differs, with its reason",
        ),
    ],
)
def test_stock_46_a_right_movement_is_saved(values):
    assert StockMovementFactory(**values).pk


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("values", "constraint"),
    [
        pytest.param({"kind": "lost"}, "kind_known|count_whole|cost_came_in", id="unknown"),
        pytest.param({"quantity": 0}, "quantity_above_zero", id="0 came in"),
        pytest.param({"used": True, "quantity": 0}, "quantity_above_zero", id="0 used"),
        pytest.param(
            {"counted": True, "quantity": -1}, "quantity_above_zero", id="a count below zero"
        ),
        # Goods are typed from their bill, so what came in always has its cost (STOCK-20).
        pytest.param({"cost": None}, "cost_came_in", id="came in with no cost"),
        pytest.param({"used": True, "cost": 5}, "cost_came_in", id="a use with a cost"),
        pytest.param({"counted": True, "cost": 5}, "cost_came_in", id="a count with a cost"),
        # What a count keeps, and nothing else does (STOCK-12).
        pytest.param({"counted": True, "said": None}, "count_whole", id="what did it say"),
        pytest.param({"counted": True, "count_key": None}, "count_whole", id="no key"),
        pytest.param({"said": 4}, "count_whole", id="goods with a count's number"),
        pytest.param({"used": True, "reason": "Spilled"}, "count_whole", id="a use with a why"),
        pytest.param(
            {"used": True, "count_key": uuid.uuid7()}, "count_whole", id="a use with a count's key"
        ),
        pytest.param({"counted": True, "said": 4}, "count_says_why", id="differs with no why"),
        pytest.param(
            {"counted": True, "said": 4, "reason": " "}, "count_says_why", id="an empty why"
        ),
    ],
)
def test_stock_12_and_20_postgresql_refuses_a_wrong_movement(values, constraint):
    refused_by_postgresql(lambda: StockMovementFactory(**values), constraint)


@pytest.mark.django_db
def test_stock_46_two_counts_of_one_product_never_share_a_moment():
    moment = timezone.now()
    first = StockMovementFactory(counted=True, happened_at=moment)
    common = {"workshop": first.workshop, "happened_at": moment}

    refused_by_postgresql(
        lambda: StockMovementFactory(counted=True, product=first.product, **common),
        "counts_in_order",
    )

    # Goods of one day share its start, and another product is counted in the same send.
    for _ in range(2):
        StockMovementFactory(product=first.product, **common)
    assert StockMovementFactory(counted=True, **common).pk


@pytest.mark.django_db
def test_stock_12_one_send_counts_a_product_once():
    first = StockMovementFactory(counted=True)

    refused_by_postgresql(
        lambda: StockMovementFactory(
            counted=True,
            workshop=first.workshop,
            product=first.product,
            count_key=first.count_key,
        ),
        "count_once",
    )


@pytest.mark.django_db
def test_a_movement_and_a_product_never_point_into_another_workshop():
    theirs = ProductFactory()

    refused_by_postgresql(
        lambda: StockMovementFactory(workshop=WorkshopFactory(), product=theirs),
        "product_same_workshop",
    )
    refused_by_postgresql(
        lambda: ProductFactory(workshop=WorkshopFactory(), category=theirs.category),
        "category_same_workshop",
    )


@pytest.mark.django_db
def test_the_words_of_each_record():
    movement = StockMovementFactory(
        used=True, quantity=Decimal("6.50"), product__name="5W-30 Castrol Edge"
    )

    assert str(movement) == "Used 6.5"
    assert str(movement.product) == "5W-30 Castrol Edge"
    assert str(Category(name="Engine oil")) == "Engine oil"
    assert [kind.label for kind in MovementKind] == ["Came in", "Used", "Counted"]
    assert StockMovement._meta.verbose_name == "stock movement"


@pytest.mark.parametrize(
    ("reason", "shown"),
    [("Spilled", "Spilled."), ("Spilled.", "Spilled."), ("Who took it?", "Who took it?")],
)
def test_stock_12_a_reason_shows_as_one_sentence(reason, shown):
    assert StockMovement(reason=reason).shown_reason == shown
