"""A stock shop's statement (docs/rules/stock.md, STOCK-31, STOCK-61): what it holds, how its
purchases print, its PDF and its page. What every shop's statement does alike, like its days, its
first and last lines and its file's name, is tested with a spare shop's: test_statement.py and
test_statement_pages.py."""

import datetime
import random
import re
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from html import unescape

import pytest
from django.db import connection
from django.template.loader import render_to_string
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.core.periods import Period
from apps.inventory.models import StockMovement, Unit
from apps.inventory.selectors import start_of
from apps.inventory.tests.factories import ProductFactory
from apps.suppliers import selectors
from apps.suppliers.models import ShopDiscount, ShopKind, ShopPayment
from apps.suppliers.purchase_money import BillFigures
from apps.suppliers.selectors import (
    GOODS_IN_A_ROW,
    ShopMoney,
    money_of,
    shops_for,
    statement_file_name,
)
from apps.suppliers.tests.factories import (
    PurchaseFactory,
    PurchaseLineFactory,
    ShopFactory,
    ShopPartFactory,
)
from apps.suppliers.tests.purchases import (
    a_bill,
    a_line,
    branch_of,
    counted,
    save,
)
from apps.suppliers.tests.statements import (
    FIRST,
    LAST,
    december,
    document_of,
    let_off,
    notes_of,
    paid,
    paper_of,
    request_of,
    rows_of,
    sheet_in,
    statement,
    text_on,
    words_of,
)
from apps.workshops.tests.factories import BranchFactory, LetterheadFactory, WorkshopFactory

pytestmark = pytest.mark.django_db

D = Decimal
NOVEMBER = datetime.date(2026, 11, 20)


@pytest.fixture
def workshop():
    return WorkshopFactory(name="Workshop A")


@pytest.fixture
def member(workshop):
    return MembershipFactory(workshop=workshop, role=Role.OFFICE)


@pytest.fixture
def office(client, member):
    client.force_login(member.user)
    return client


@pytest.fixture
def shop(workshop):
    return ShopFactory(workshop=workshop, stock=True, name="Malabar Lubes")


def product(workshop, name, unit=Unit.LITRE):
    return ProductFactory(workshop=workshop, name=name, unit=unit)


def bought(shop, *goods, on=None, total=None, **values):
    """A purchase with a line for each of these, a product's name, how many and its amount, and the
    total its bill says, the lines' sum unless it is given."""
    lines = [(name, D(quantity), D(amount)) for name, quantity, amount in goods]
    total = sum((amount for *_rest, amount in lines), D("0")) if total is None else D(total)
    values = {"total": total, "gst": D("0"), "bill_date": on or december(3)} | values
    purchase = PurchaseFactory(workshop=shop.workshop, shop=shop, **values)
    for name, quantity, amount in lines:
        PurchaseLineFactory(
            workshop=shop.workshop,
            purchase=purchase,
            movement__product=product(shop.workshop, name),
            movement__quantity=quantity,
            amount=amount,
        )
    return purchase


def goods_in(shop):
    """What the paper says of the goods of its one purchase."""
    (row,) = rows_of(paper_of(statement(shop, None, None, Period.ALL_TIME)))[:-1]
    return row[2]


# ---------- What it holds ----------


def test_stock_31_its_lines_are_its_purchases_payments_and_discounts_with_what_is_to_pay_after(
    shop,
):
    bought(shop, ("Castrol", "40", "23475"), on=NOVEMBER)
    first = bought(shop, ("Castrol", "20", "19000"), ("BMW blue", "10", "3200"), on=december(2))
    payment = paid(shop, "15000", december(6))
    second = bought(shop, ("ATE", "5", "2250.40"), on=december(10))
    discount = let_off(shop, "150.40", december(13))

    made = statement(shop)

    assert made.before.to_pay == 23475
    assert [line.record for line in made.lines] == [first, payment, second, discount]
    assert [line.after.balance for line in made.lines] == [45675, 30675, D("32925.40"), 32775]
    assert (made.purchases, made.purchased, made.paid, made.discount) == (
        2,
        D("24450.40"),
        15000,
        D("150.40"),
    )
    assert [line.product.name for line in made.lines[0].goods.lines] == ["Castrol", "BMW blue"]
    assert made.lines[1].goods is None


def test_stock_31_a_purchase_stands_on_its_bills_date_and_no_other_day(shop):
    """Not the day it was typed, and not the one its goods stand on in the shelf's history."""
    late = bought(shop, ("Castrol", "1", "900"), on=december(2))
    early = bought(shop, ("Castrol", "1", "700"), on=NOVEMBER, typed_at=timezone.now())
    movements = StockMovement.objects.filter(product__workshop=shop.workshop)
    movements.update(happened_at=start_of(december(9)))

    made = statement(shop)

    assert [line.record for line in made.lines] == [late]
    assert made.lines[0].record.day == december(2)
    assert made.before.to_pay == early.total


def test_shop_83_of_one_day_the_purchases_come_first_each_as_it_was_typed(shop):
    now = timezone.now()

    def typed(hours):
        return {"typed_at": now - timedelta(hours=hours)}

    discount = let_off(shop, "100", december(2), **typed(9))
    payment = paid(shop, "900", december(2), **typed(8))
    second = bought(shop, ("Castrol", "1", "600"), on=december(2), **typed(5))
    first = bought(shop, ("Castrol", "1", "400"), on=december(2), **typed(6))

    made = statement(shop)

    assert [line.record for line in made.lines] == [first, second, payment, discount]
    assert [line.after.balance for line in made.lines] == [400, 1000, 100, 0]


def some_rows(shop, seed):
    """Purchases, payments and discounts in any order, over some days."""
    chance = random.Random(seed)  # noqa: S311 (a test's made-up rows, not a secret)
    for _ in range(18):
        on = FIRST + timedelta(days=chance.randrange(-12, 14))
        amount = D(chance.randrange(1, 900000)) / 100
        kind = chance.choice([bought, bought, paid, let_off])
        if kind is bought:
            goods = [("Castrol", "1", str(amount))] * chance.randint(1, 3)
            bought(shop, *goods, on=on)
        else:
            kind(shop, amount, on)


@pytest.mark.parametrize("seed", range(4))
def test_shop_42_its_last_line_is_the_figure_of_the_shops_page_and_of_the_list(
    workshop, shop, seed
):
    some_rows(shop, seed)

    page = money_of(workshop, branch_of(workshop), shop)
    listed = shops_for(workshop, branch_of(workshop), ShopKind.STOCK).turned_on[0].money

    # Every figure, not only what is to pay, whatever the period's first day.
    for first, last, period in ((None, None, Period.ALL_TIME), (FIRST, LAST, Period.CUSTOM)):
        assert statement(shop, first, last, period).after == page == listed


@pytest.mark.parametrize("seed", range(4))
def test_shop_73_two_periods_back_to_back_join_with_no_gap(shop, seed):
    some_rows(shop, seed)
    whole = statement(shop, NOVEMBER, LAST)

    for day in (1, 5, 11):
        first = statement(shop, NOVEMBER, december(day))
        second = statement(shop, december(day + 1), LAST)

        assert first.after == second.before
        together = [line.record for made in (first, second) for line in made.lines]
        assert together == [line.record for line in whole.lines]
        for figure in ("purchases", "purchased", "paid", "discount"):
            assert getattr(first, figure) + getattr(second, figure) == getattr(whole, figure)


def test_shop_3_it_holds_only_this_shops_purchases_of_this_branch(workshop, shop):
    own = bought(shop, ("Castrol", "1", "900"))
    PurchaseFactory(
        workshop=workshop,
        branch=BranchFactory(workshop=workshop),
        shop=shop,
        bill_date=december(3),
    )
    bought(ShopFactory(workshop=workshop, stock=True), ("Castrol", "1", "77"))

    made = statement(shop)

    assert [line.record for line in made.lines] == [own]
    assert made.before == ShopMoney()


def test_stock_31_a_purchase_counts_as_its_own_lines_in_the_limit(shop, monkeypatch):
    monkeypatch.setattr(selectors, "STATEMENT_LINES", 4)
    # What stood before the period is one line, however many goods it brought.
    bought(shop, *[("Castrol", "1", "10")] * 9, on=NOVEMBER)
    bought(shop, *[("Castrol", "1", "10")] * 3)
    paid(shop, "10", december(4))

    assert len(statement(shop).lines) == 2

    bought(shop, ("Castrol", "1", "10"), on=december(5))

    assert statement(shop) is None
    assert statement(shop, last=december(4)) is not None


def test_shop_88_the_goods_of_a_long_period_are_never_read_whole(shop, monkeypatch):
    monkeypatch.setattr(selectors, "STATEMENT_LINES", 3)
    bought(shop, *[("Castrol", "1", "10")] * 9)

    with CaptureQueriesContext(connection) as queries:
        assert statement(shop) is None

    asked = queries.captured_queries[-1]["sql"]
    assert "suppliers_purchaseline" in asked
    assert "LIMIT 4" in asked


@pytest.mark.parametrize(("period", "made"), [(Period.CUSTOM, 10), (Period.ALL_TIME, 6)])
def test_shop_72_a_longer_statement_makes_no_more_queries(shop, period, made):
    """One more than a spare shop's, for the goods of its purchases."""
    for count in (1, 9):
        for _ in range(count):
            bought(shop, ("Castrol", "1", "10"), ("BMW blue", "1", "10"))
            paid(shop, "5", december(4))
        with CaptureQueriesContext(connection) as queries:
            statement(shop, period=period)
        # The test's own finds the branch first.
        assert len(queries) - 1 == made


# ---------- The paper ----------


def test_stock_31_the_paper_says_every_purchase_as_its_bill_has_it_and_nothing_else(shop):
    bought(shop, ("5W-30 Castrol Edge", "40", "23475"), on=NOVEMBER)
    bought(
        shop,
        ("5W-30 Castrol Edge", "20", "19600"),
        ("BMW blue", "10.5", "3200.50"),
        on=december(4),
        total="27404",
        gst=D("4104.10"),
        other_charge=D("499"),
        bill_number="KL/4521",
    )
    paid(shop, "15000", december(6), method="upi")
    bought(
        shop,
        ("5W-30 Castrol Edge", "4", "3900"),
        ("5W-30 Castrol Edge", "1", "0"),
        on=december(8),
        total="3750",
        discount=D("149.60"),
    )
    let_off(shop, "150", december(13))

    paper = paper_of(statement(shop))

    # Every word of it, so nothing that is not in this list can ever print (SHOP-80).
    assert words_of(paper[: paper.index("<tbody>")]) == (
        "Malabar Lubes 1-Dec-2026 to 15-Dec-2026, 2 purchases Statement "
        "DATE billed or paid BILL DETAILS PURCHASED PAID DISCOUNT TO PAY"
    )
    assert rows_of(paper) == [
        ["30-Nov-2026", "", "To pay before this period", "", "", "", "23,475.00"],
        [
            "4-Dec-2026",
            "KL/4521",
            "5W-30 Castrol Edge 20 litres, 19,600.00 BMW blue 10.5 litres, 3,200.50 "
            "GST 4,104.10 Other charge 499.00 Round off 0.40",
            "27,404.00",
            "",
            "",
            "50,879.00",
        ],
        ["6-Dec-2026", "", "Payment, UPI", "", "15,000.00", "", "35,879.00"],
        [
            "8-Dec-2026",
            "",
            "5W-30 Castrol Edge 4 litres, 3,900.00 5W-30 Castrol Edge 1 litre, free "
            "Discount -149.60 Round off -0.40",
            "3,750.00",
            "",
            "",
            "39,629.00",
        ],
        ["13-Dec-2026", "", "Discount", "", "", "150.00", "39,479.00"],
        [
            "15-Dec-2026",
            "",
            "To pay by Workshop A",
            "31,154.00",
            "15,000.00",
            "150.00",
            "39,479.00",
        ],
    ]
    assert words_of(paper[paper.index("</tbody>") :]) == (
        "Made by Workshop A on 15-Dec-2026 at 3:05 PM."
    )


@pytest.mark.parametrize(
    ("many", "words"),
    [(0, "no purchases"), (1, "1 purchase"), (2, "2 purchases"), (1234, "1,234 purchases")],
)
def test_stock_31_its_head_counts_its_purchases(shop, many, words):
    made = statement(shop, None, None, Period.ALL_TIME)
    line = selectors.StatementLine(None, ShopMoney(purchases=many))

    paper = render_to_string(
        "suppliers/_statement.html",
        {"statement": replace(made, before=ShopMoney(), lines=[line])},
        request=request_of(shop),
    )

    days = words_of(re.search(r'<p class="statement-days">.*?</p>', paper)[0])
    assert days == f"Up to 15-Dec-2026, {words}"


def test_stock_31_a_bill_with_no_number_leaves_its_place_empty(shop):
    bought(shop, ("Castrol", "1", "900"))

    assert rows_of(paper_of(statement(shop)))[1][1] == ""


def test_stock_4_every_quantity_stands_with_its_unit(workshop, shop, member):
    metres = product(workshop, "Fuel hose", Unit.METRE)
    pieces = product(workshop, "Mann", Unit.PIECE)
    lines = [a_line(metres, "1", "90"), a_line(pieces, "5", "1250")]
    save(member, shop, a_bill(*lines, bill_date=december(3)))

    assert goods_in(shop) == "Fuel hose 1 metre, 90.00 Mann 5 pieces, 1,250.00"


def test_stock_31_when_its_bill_says_another_total_the_paper_says_which_and_why(
    workshop, shop, member
):
    """The shop looks for its own bill, whose total is not what is owed for it here (STOCK-24). The
    paper says only what that bill says: whether the rest is typed already, nobody here knows."""
    oil = a_line(product(workshop, "Castrol"), "10", "10000")
    save(member, shop, a_bill(oil, total="14160", bill_date=december(3), car_parts="2360"))

    (row,) = rows_of(paper_of(statement(shop, None, None, Period.ALL_TIME)))[:-1]

    said = "The bill says 14,160.00: 2,360.00 of it is for car parts, with any GST on them."
    assert row[2] == f"Castrol 10 litres, 10,000.00 GST 1,800.00 {said}"
    assert row[3] == "11,800.00"


def test_stock_66_what_a_bill_takes_off_for_goods_given_back_is_its_discount(
    workshop, shop, member
):
    """The paper has the bill's own total, and names nothing that the shop's bill does not."""
    oil = a_line(product(workshop, "Castrol"), "10", "10000")
    save(member, shop, a_bill(oil, total="9440", bill_date=december(3), discount="2360"))

    (row,) = rows_of(paper_of(statement(shop, None, None, Period.ALL_TIME)))[:-1]

    assert row[2] == "Castrol 10 litres, 10,000.00 GST 1,800.00 Discount -2,360.00"
    assert row[3] == "9,440.00"


def test_stock_49_what_stands_under_a_purchase_adds_up_to_what_is_owed(shop):
    """Whoever adds the paper up by eye comes to its Purchased, to the paisa."""
    for figures in (
        BillFigures(D("11800"), D("1800.40")),
        BillFigures(D("12299"), D("1800"), other_charge=D("500")),
        BillFigures(D("11160"), D("1800"), discount=D("640.25")),
        BillFigures(D("10915"), D("1665"), D("250"), D("1000")),
        BillFigures(D("9999.60")),
    ):
        purchase = bought(
            shop,
            ("Castrol", "10", "10000"),
            total=figures.total,
            gst=figures.gst,
            other_charge=figures.other_charge,
            discount=figures.discount,
        )
        said = goods_in(shop)
        amounts = [D(one.replace(",", "")) for one in re.findall(r"-?[\d,]+\.\d\d", said)]
        assert sum(amounts) == purchase.total, said
        purchase.lines.all().delete()
        purchase.delete()


def test_stock_31_and_shop_80_the_paper_never_holds_what_is_the_workshops_own(workshop, member):
    """Each thing the two rules name that a stock shop's records can hold today, filled with a
    marked value: one bought at 1,000 and sold at 6,543 leaves 5,543, which is 554% of its
    cost."""
    typist = MembershipFactory(workshop=workshop, user__username="marked-typist").user
    shop = ShopFactory(
        workshop=workshop, stock=True, name="Kochi Oils", phone="9000000077", address="Marked Road"
    )
    LetterheadFactory(
        workshop=workshop,
        address="Marked Street",
        phone="+91 90000 00088",
        email="marked@example.com",
        contact_name="Marked Manager",
    )
    oil = ProductFactory(
        workshop=workshop,
        name="Castrol",
        usually_kept=D("777"),
        selling_price=D("6543"),
    )
    purchase = save(member, shop, a_bill(a_line(oil, "10", "10000"), bill_date=december(3)))
    type(purchase).objects.filter(pk=purchase.pk).update(typed_by=typist)
    counted(oil, "888", reason="Marked reason", said=D("999"), typed_by=typist)
    paid(shop, "2500", december(4), note="Marked note, Ramesh", typed_by=typist)
    let_off(shop, "150", december(4), note="Marked offer", typed_by=typist)
    made = statement(shop)
    context = {"statement": made, "file_name": statement_file_name(made)}

    printed = render_to_string(
        "suppliers/statement_pdf.html", context, request=request_of(shop)
    ).lower()

    assert "castrol" in printed
    for kept_back in (
        "marked",
        "ramesh",
        "9000000077",
        "90000 00088",
        "777",
        "888",
        "999",
        "6,543",
        "5,543",
        "554",
        "<img",
        typist.shown_name().lower(),
    ):
        assert kept_back not in printed, kept_back


# ---------- A shop with an account on the other list too ----------

CARS = "Parts for a car have a statement of their own."
STOCK = "Goods for stock have a statement of their own."


def test_stock_61_each_of_two_papers_says_that_the_other_one_is_there(workshop, shop):
    spare = ShopFactory(workshop=workshop, name="MALABAR LUBES")
    ShopPartFactory(workshop=workshop, shop=spare, ordered_on=NOVEMBER)
    bought(shop, ("Castrol", "1", "900"))

    assert notes_of(paper_of(statement(shop)))[0] == CARS
    assert notes_of(paper_of(statement(spare)))[0] == STOCK


def test_stock_61_a_shop_with_one_account_says_nothing_of_another(workshop, shop):
    """Nor does one whose other account is still empty."""
    bought(shop, ("Castrol", "1", "900"))
    alone = notes_of(paper_of(statement(shop)))
    empty = ShopFactory(workshop=workshop, name="Malabar Lubes")

    assert alone == notes_of(paper_of(statement(shop)))
    assert alone == ["Made by Workshop A on 15-Dec-2026 at 3:05 PM."]
    assert notes_of(paper_of(statement(empty)))[0] == STOCK


def test_stock_61_an_advance_alone_on_the_other_account_is_named_too(workshop, shop):
    """The shop's own book has that money as well, so this paper alone never agrees with it."""
    bought(shop, ("Castrol", "1", "900"))
    paid(ShopFactory(workshop=workshop, name="Malabar Lubes"), "500", NOVEMBER)

    assert notes_of(paper_of(statement(shop)))[0] == CARS


def test_stock_61_the_two_files_never_have_one_name(workshop, shop):
    spare = ShopFactory(workshop=workshop, name="Malabar Lubes")
    ShopPartFactory(workshop=workshop, shop=spare)
    days = "1-Dec-2026 to 15-Dec-2026"

    assert statement_file_name(statement(shop)) == f"Malabar Lubes Statement for stock {days}"
    # It has nothing to add to a paper on the other list, whose shop has bought nothing yet.
    assert statement_file_name(statement(spare)) == f"Malabar Lubes Statement {days}"

    bought(shop, ("Castrol", "1", "900"))

    assert statement_file_name(statement(spare)) == f"Malabar Lubes Statement for car parts {days}"


# ---------- Its PDF ----------


def a_block(shop, products, on=None):
    """A purchase of so many products."""
    return bought(shop, *[(f"Filter {n}", "1", "10") for n in range(products)], on=on)


def filters_on(page):
    return re.findall(r"Filter \d+", text_on(page))


def test_stock_31_a_purchase_of_one_row_never_breaks_over_two_pages(shop):
    for day in range(1, 11):
        a_block(shop, GOODS_IN_A_ROW, on=december(day))

    document = document_of(statement(shop))

    assert len(document.pages) >= 4
    for page in document.pages:
        # Every purchase a page has is whole: all its products, under its own day.
        days = re.findall(r"\b\d{1,2}-Dec-2026", text_on(page).partition("To pay by")[0])
        assert len(filters_on(page)) == len(set(days) - {"15-Dec-2026"}) * GOODS_IN_A_ROW


def test_stock_31_a_long_purchase_goes_on_in_rows_of_ten(shop):
    a_block(shop, 2 * GOODS_IN_A_ROW + 3, on=december(2))

    rows = rows_of(paper_of(statement(shop, None, None, Period.ALL_TIME)))[:-1]

    assert [len(re.findall(r"Filter \d+", row[2])) for row in rows] == [10, 10, 3]
    # Its day, its money and what is to pay after it stand once, with its first products.
    assert (rows[0][0], rows[0][3], rows[0][6]) == ("2-Dec-2026", "230.00", "230.00")
    assert [row[:2] + row[3:] for row in rows[1:]] == [[""] * 6] * 2


def test_stock_31_what_its_bill_has_under_a_long_purchase_stands_under_its_last_product(shop):
    goods = [("Castrol", "1", "1000")] * (GOODS_IN_A_ROW + 1)
    bought(shop, *goods, total="12980", gst=D("1980"))

    first, second = rows_of(paper_of(statement(shop)))[1:-1]

    assert ("GST" in first[2], second[2].endswith("1,000.00 GST 1,980.00")) == (False, True)


@pytest.mark.parametrize("products", [GOODS_IN_A_ROW + 2, 26, 28, 57, 58])
def test_stock_31_and_shop_85_a_long_purchase_breaks_well_wherever_it_ends(shop, products):
    """The lengths whose last lines fall near a page's foot. In one row that may break anywhere,
    these left page 1 with the shop's name alone, a page with no headings, or the last line alone
    (found by the review on 2026-12-19)."""
    a_block(shop, products, on=december(2))

    pages = document_of(statement(shop, None, None, Period.ALL_TIME)).pages
    found = [filters_on(page) for page in pages]

    assert found[0][:GOODS_IN_A_ROW] == [f"Filter {n}" for n in range(GOODS_IN_A_ROW)]
    assert [name for names in found for name in names] == [f"Filter {n}" for n in range(products)]
    for page, names in zip(pages, found, strict=True):
        assert names, "A page with no product on it."
        assert "PURCHASED" in text_on(page)
        # A product never splits from how many and its amount.
        assert text_on(page).count("1 litre") == len(names)


def test_stock_31_no_line_stands_between_two_rows_of_one_purchase(shop):
    """A thin line is under each purchase, so one inside it would make it read as two."""
    a_block(shop, GOODS_IN_A_ROW + 1, on=december(2))

    (page,) = document_of(statement(shop)).pages
    under = {}
    for row in page._page_box.descendants():
        if getattr(row, "element_tag", None) == "tr" and row.element is not None:
            lines = {cell.border_bottom_width for cell in row.children}
            under.setdefault(row.element.get("class", ""), set()).update(lines)

    assert under["statement-goes-on"] == {0}
    # The purchase's last row has its line.
    assert 0 not in under[""]


def test_stock_31_its_day_and_its_bill_never_stand_without_its_first_products(shop):
    """Wherever on a page a long purchase starts, at its very foot too."""
    for _ in range(27):
        paid(shop, "10", december(1))
    bought(shop, *[(f"Filter {n}", "1", "10") for n in range(12)], on=december(2), bill_number="KL")
    made = statement(shop)
    *payments, purchase = made.lines
    starts = set()

    for before in range(12, 28):
        lines = [*payments[:before], purchase]
        pages = document_of(replace(made, lines=lines)).pages
        (start,) = [index for index, page in enumerate(pages) if "KL" in text_on(page)]
        starts.add(start)
        assert filters_on(pages[start])[:GOODS_IN_A_ROW] == [f"Filter {n}" for n in range(10)]

    assert starts == {0, 1}, f"The places tried no longer reach a page's foot: {starts}"


def test_stock_31_a_crore_stays_on_one_line_and_every_word_inside_its_column(shop):
    bought(
        shop,
        ("W" * 100, "999999.99", "11248650.55"),
        total="13275000",
        gst=D("2024757.10"),
        other_charge=D("1592.35"),
        bill_number="INV/2026-27/" + "9" * 28,
        bill_date=december(1),
    )

    (page,) = document_of(statement(shop)).pages
    measured = 0
    for cell in page._page_box.descendants():
        if getattr(cell, "element_tag", None) != "td" or cell.element is None:
            continue
        for word in (child for child in cell.descendants() if hasattr(child, "text")):
            measured += 1
            assert word.position_x >= cell.content_box_x() - 0.01, word.text
            assert word.position_x + word.width <= cell.content_box_x() + cell.width + 0.01, (
                word.text
            )

    assert measured >= 12
    for figure in ("1,12,48,650.55", "1,32,75,000.00", "GST 20,24,757.10"):
        assert figure in text_on(page)


# ---------- Its page ----------


def its(shop, name, query=""):
    return reverse(f"suppliers:{name}", kwargs={"key": shop.pk}) + query


def test_shop_86_the_shops_page_opens_it_for_the_period_shown_and_it_goes_back_there(office, shop):
    today = timezone.localdate()
    for _ in range(46):
        bought(shop, ("Castrol", "1", "900"), on=today)
    as_left = "?period=all_time&page=2"

    shops_page = office.get(its(shop, "stock_shop", as_left)).text
    link = re.search(
        r'<a class="btn btn--small" href="([^"]+)">(?:(?!</a>).)*Statement</a>', shops_page
    )
    page = office.get(unescape(link[1])).text

    assert unescape(link[1]) == its(shop, "stock_shop_statement", as_left)
    back = its(shop, "stock_shop", as_left).replace("&", "&amp;")
    assert f'<a class="back" href="{back}"' in page
    assert "46 purchases" in sheet_in(page)
    pdf = its(shop, "stock_shop_statement_pdf", "?period=all_time")
    assert f'href="{pdf}" target="_blank" data-way="open">' in page


def test_stock_31_its_page_lights_stock_shops_and_never_offers_the_day_received(office, shop):
    bought(shop, ("Castrol", "1", "900"), on=timezone.localdate())

    page = office.get(its(shop, "stock_shop_statement", "?by=received")).text

    assert re.search(
        r'<a[^>]*href="/stock-shops/"[^>]*aria-current="page"|aria-current="page"[^>]*href="/stock-shops/"',
        page,
    )
    assert "by=received" not in page[page.index('<main class="app-main">') :]


def test_shop_74_the_pdfs_address_answers_with_it_named_after_the_shop(office, shop):
    bought(shop, ("Castrol", "1", "900"))

    answer = office.get(
        its(shop, "stock_shop_statement_pdf", "?period=custom&from=2026-12-01&to=2026-12-15")
    )

    assert answer["Content-Type"] == "application/pdf"
    assert answer["Content-Disposition"] == (
        'inline; filename="Malabar Lubes Statement 1-Dec-2026 to 15-Dec-2026.pdf"'
    )
    assert answer.content.startswith(b"%PDF-")


def test_shop_86_a_shop_paid_before_anything_was_bought_has_one_too(office, shop):
    address = its(shop, "stock_shop_statement")
    assert address not in office.get(its(shop, "stock_shop")).text

    paid(shop, "5000", timezone.localdate())
    shops_page = office.get(its(shop, "stock_shop")).text

    assert "Nothing bought yet" in shops_page
    assert address in shops_page
    paper = sheet_in(office.get(address).text)
    assert "no purchases" in paper
    assert "Advance" in words_of(paper)


def test_shop_75_a_turned_off_shop_still_has_its_statement(office, shop):
    today = timezone.localdate()
    bought(shop, ("Castrol", "1", "900"), on=today)
    paid(shop, "900", today)
    shop.is_active = False
    shop.save()

    assert its(shop, "stock_shop_statement") in office.get(its(shop, "stock_shop")).text
    assert "Nothing to pay" in words_of(
        sheet_in(office.get(its(shop, "stock_shop_statement")).text)
    )


def test_shop_2_a_statement_is_found_only_on_its_own_lists_address(office, workshop, shop):
    spare = ShopFactory(workshop=workshop)

    for name in ("statement", "stock_shop_statement"):
        for ending in ("", "_pdf"):
            own, other = (spare, shop) if name == "statement" else (shop, spare)
            assert office.get(its(own, name + ending)).status_code == 200
            assert office.get(its(other, name + ending)).status_code == 404


def test_shop_87_the_stock_shops_cash_purchase_will_have_none(office, workshop):
    cash = ShopFactory(workshop=workshop, stock=True, name="Cash purchase", is_cash_purchase=True)
    bought(cash, ("Castrol", "1", "900"), on=timezone.localdate())

    shops_page = office.get(its(cash, "stock_shop")).text

    assert "Purchase history" in shops_page
    assert "Statement" not in shops_page
    for name in ("stock_shop_statement", "stock_shop_statement_pdf"):
        assert office.get(its(cash, name)).status_code == 404


def test_shop_88_a_period_too_long_says_what_to_do_and_makes_no_pdf(office, shop, monkeypatch):
    monkeypatch.setattr(selectors, "STATEMENT_LINES", 2)
    bought(shop, *[("Castrol", "1", "10")] * 3, on=timezone.localdate())

    page = office.get(its(shop, "stock_shop_statement", "?period=all_time")).text
    pdf = office.get(its(shop, "stock_shop_statement_pdf", "?period=all_time"))

    assert "Too long for one statement" in page
    assert "One statement holds 1,000 lines, and each line of a purchase is one." in page
    assert '<article class="sheet"' not in page
    assert (pdf.status_code, pdf.url) == (
        302,
        its(shop, "stock_shop_statement", "?period=all_time"),
    )


def test_shop_42_its_figures_are_those_of_the_records_alone(shop):
    """The plain sum of the rows, added up here by hand."""
    some_rows(shop, 7)

    made = statement(shop, None, None, Period.ALL_TIME)

    owed = sum(
        (line.amount for purchase in shop_purchases(shop) for line in purchase.lines.all()), D("0")
    )
    given = sum(
        (record.amount for model in (ShopPayment, ShopDiscount) for record in model.objects.all()),
        D("0"),
    )
    assert made.after.balance == owed - given


def shop_purchases(shop):
    return [
        line.record for line in statement(shop, None, None, Period.ALL_TIME).lines if line.goods
    ]
