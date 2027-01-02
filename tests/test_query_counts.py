"""A longer list never means more queries (CONTRIBUTING.md, Tests).

A page that asks the database once for each row gets slower with every row, and
nobody sees it until a workshop has thousands of them. So each page that shows rows
is opened with a few rows and with many, and must make the same number of queries.

Like the permission matrix, this test finds every page by itself, so a new page must
say here whether it shows rows.
"""

import itertools
import re
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.decorators import login_not_required
from django.db import connection
from django.http import HttpResponse
from django.test.utils import CaptureQueriesContext
from django.urls import path, reverse
from django.utils import timezone
from test_permissions import PAGES

from apps.accounts.tests.factories import DeviceCodeFactory, MembershipFactory, signed_in_device
from apps.billing.tests.factories import BillFactory, BillLineFactory, PaymentFactory
from apps.inventory.selectors import start_of
from apps.inventory.tests.factories import (
    CategoryFactory,
    ProductFactory,
    StockMovementFactory,
)
from apps.jobs.models import HoldReason, JobCardStatus, StepKind
from apps.jobs.tests.factories import (
    ConcernFactory,
    JobCardFactory,
    JobCardStepFactory,
    JobLineFactory,
)
from apps.staff.tests.factories import StaffMemberFactory
from apps.suppliers.models import ShopKind
from apps.suppliers.purchase_money import USUAL_GST, gst_of
from apps.suppliers.services import add_cash_purchase
from apps.suppliers.tests.factories import (
    PurchaseFactory,
    PurchaseLineFactory,
    ShopDiscountFactory,
    ShopFactory,
    ShopPartFactory,
    ShopPaymentFactory,
)
from apps.vehicles.tests.factories import CustomerFactory
from apps.workshops.models import Branch
from apps.workshops.tests.factories import BranchFactory

FEW = 2
MANY = 12

#: Pages that show no rows.
NO_ROWS = {
    "accounts:sign_in",
    "accounts:sign_in_code",
    "accounts:sign_out",
    # These two answer a GET by going to Logins and devices, and a send that went through,
    # or New code's refused name, shows it through the same selector;
    # apps/accounts/tests/test_logins_page.py opens New code's answer with its code card.
    "accounts:link_device",
    "accounts:remove_device",
    # These four answer a GET by going to the list. A refused send shows the list
    # through the same selector, and apps/staff/tests/test_pages.py opens it both ways.
    "staff:new",
    "staff:edit",
    "staff:turn_off",
    "staff:turn_on",
    # A new card has no rows yet. jobs:create answers a GET by going to another page, and a
    # refused send shows the same page with what was typed.
    "jobs:new",
    "jobs:create",
    # It shows the job card's page, through the same selector as jobs:edit.
    "jobs:cancel",
    # These two answer a GET with the job card's page, through the same selector as jobs:edit,
    # and a send goes there.
    "jobs:close_follow_up",
    "jobs:add_inspection",
    # These two answer a GET by going to the board. Their sends go there too.
    "jobs:off_hold",
    "jobs:mark_completed",
    # What one plate names: one car, never a list (KNOWN-4).
    "jobs:known_plate",
    # Whether one name has a word that nobody knows (NAME-20).
    "jobs:job_spelling",
    # It adds up what the page sends, and reads no record (JOB-76).
    "jobs:card_total",
    # One row of the workshop's own settings (PART-32). Its saving address answers a GET by going to
    # the page.
    "jobs:workshop_settings",
    "jobs:workshop_settings_save",
    "jobs:markup_line",
    "suppliers:part_spelling",
    # It shows the bill page, through the same selector as billing:bill.
    "billing:settle",
    # One letterhead, the newest, never a list of its versions (PROFILE-16). Its saving
    # address answers a GET by going to it, and its logo is one picture (PROFILE-17).
    "billing:workshop_profile",
    "billing:workshop_profile_save",
    "billing:logo",
    # These five show a product's page, through the same selectors as inventory:product.
    "inventory:edit_product",
    "inventory:keep_selling_price",
    "inventory:turn_off_product",
    "inventory:turn_on_product",
    "inventory:count_product",
    # One product's number.
    "inventory:count_difference",
    # These four show a shop's page, through the same selectors as suppliers:shop.
    "suppliers:edit_shop",
    "suppliers:turn_off_shop",
    "suppliers:turn_on_shop",
    "suppliers:pay_shop",
    # These three show Parts in hand, or a shop's page, with their card open, as
    # suppliers:change_part does.
    "suppliers:delete_part",
    "suppliers:delete_payment",
    "suppliers:delete_discount",
    # One sum, and one shop's figures.
    "suppliers:part_sum",
    "suppliers:what_is_left",
    "suppliers:stock_shop_what_is_left",
    # These four show a stock shop's page, through the same selectors as suppliers:stock_shop, and
    # the fifth with its card open, as a spare shop's does.
    "suppliers:edit_stock_shop",
    "suppliers:turn_off_stock_shop",
    "suppliers:turn_on_stock_shop",
    "suppliers:pay_stock_shop",
    "suppliers:delete_stock_payment",
    # It answers a GET by going to the purchase, on its shop's page.
    "suppliers:purchase",
    # A card for the script of a purchase's page, with the product's boxes alone: any other ask goes
    # to the Stock list.
    "suppliers:new_product_of_purchase",
}


def staff_list_rows(member):
    return reverse("staff:list"), lambda: StaffMemberFactory(workshop=member.workshop)


def board_cars(member):
    """What adds one car to the live board, with all a car brings: a lead mechanic, so a chip,
    a concern and a job in its drawer, and every second car on hold, with its step
    (BOARD-30)."""
    workshop = member.workshop
    added = itertools.count()

    def add_car():
        held = next(added) % 2 == 1
        card = JobCardFactory(
            workshop=workshop,
            lead_mechanic=StaffMemberFactory(workshop=workshop),
            hold=HoldReason.PARTS if held else "",
        )
        ConcernFactory(workshop=workshop, job_card=card)
        JobLineFactory(workshop=workshop, job_card=card)
        if held:
            JobCardStepFactory(
                workshop=workshop, job_card=card, kind=StepKind.ON_HOLD, hold=HoldReason.PARTS
            )

    return add_car


def live_board_rows(member):
    return reverse("jobs:live_board"), board_cars(member)


def hold_page_rows(member):
    """The hold page shows the board, with Put On Hold: Other's card open for one car."""
    card = JobCardFactory(workshop=member.workshop)
    return reverse("jobs:hold", kwargs={"key": card.pk}), board_cars(member)


def completed_cars(member):
    """What adds one car to the Completed list, with all a card brings there: its car's model
    and brand, a customer, and its Completed step (COMPLETED-31)."""
    workshop = member.workshop

    def add_car():
        card = JobCardFactory(
            workshop=workshop,
            status=JobCardStatus.COMPLETED,
            customer=CustomerFactory(workshop=workshop),
        )
        JobCardStepFactory(workshop=workshop, job_card=card, kind=StepKind.COMPLETED)

    return add_car


def completed_list_rows(member):
    return reverse("jobs:completed_list"), completed_cars(member)


def undo_page_rows(member):
    """The undo page shows the Completed list, with Undo Completion's question open for one car
    (COMPLETED-29)."""
    card = JobCardFactory(workshop=member.workshop, status=JobCardStatus.COMPLETED)
    return reverse("jobs:undo_completion", kwargs={"key": card.pk}), completed_cars(member)


def follow_up_cars(member):
    """What adds one car to the Follow-up list, with all a row brings: its car's model and brand,
    a customer with a number, its No charge step with the reason, and two jobs not done
    (FOLLOW-10, FOLLOW-16)."""
    workshop = member.workshop

    def add_car():
        card = JobCardFactory(
            workshop=workshop,
            status=JobCardStatus.NO_CHARGE,
            customer=CustomerFactory(workshop=workshop),
        )
        JobCardStepFactory(
            workshop=workshop,
            job_card=card,
            kind=StepKind.NO_CHARGE,
            reason="Free check. Charge 1,000 on the next visit",
        )
        JobLineFactory(workshop=workshop, job_card=card)
        JobLineFactory(workshop=workshop, job_card=card)

    return add_car


def follow_up_list_rows(member):
    return reverse("jobs:follow_up_list"), follow_up_cars(member)


def not_coming_back_rows(member):
    """Not coming back's page shows the Follow-up list, with its question open for one car
    (FOLLOW-14)."""
    card = JobCardFactory(workshop=member.workshop, status=JobCardStatus.SETTLED)
    JobLineFactory(workshop=member.workshop, job_card=card)
    return reverse("jobs:not_coming_back", kwargs={"key": card.pk}), follow_up_cars(member)


def logins_rows(member):
    """Logins and devices, with a Floor login and its device, with an owner's device code,
    for each row (SIGN-62)."""

    def add_row():
        login = MembershipFactory(workshop=member.workshop)
        code = DeviceCodeFactory(user=login.user, made_by=member.user, used=True)
        signed_in_device(login.user, code)

    return reverse("accounts:logins_and_devices"), add_row


def paid_bills_rows(member):
    """Paid bills, with a settled bill and its payment for each row, paid today, the owners'
    first period (PAID-24). Each is a crore with paise, so the accessibility test, which makes its
    pages this way, measures the figures a big workshop has in a year (docs/DESIGN.md)."""

    def add_row():
        amount = Decimal("11248650.55")
        bill = BillFactory(workshop=member.workshop, job_card__labour=amount)
        PaymentFactory(workshop=member.workshop, bill=bill, amount=amount)

    return reverse("billing:paid_bills"), add_row


def discount_audit_rows(member):
    """The discount audit, with a bill settled today with a large discount for each row, its
    payment and who settled it (PAID-24)."""

    def add_row():
        bill = BillFactory(
            workshop=member.workshop,
            job_card__labour=Decimal("43000"),
            discount=Decimal("5000"),
        )
        PaymentFactory(workshop=member.workshop, bill=bill, amount=Decimal("38000"))

    return reverse("billing:discount_audit"), add_row


def settled_bill_rows(member):
    """A settled bill's page with its change box, through the change address's GET, with its
    rows: the bill's own lines (SETTLE-51, SETTLE-74)."""
    bill = BillFactory(workshop=member.workshop, job_card__labour=Decimal("43000"))
    PaymentFactory(workshop=member.workshop, bill=bill, amount=Decimal("40000"))

    def add_row():
        BillLineFactory(workshop=member.workshop, bill=bill)

    keys = {"key": bill.job_card_id, "change_key": uuid.uuid7()}
    return reverse("billing:change_payments", kwargs=keys), add_row


def cancel_page_rows(member):
    """A settled bill's page with its cancel question open, through the cancel address's GET,
    with its rows: the card's cancelled bills, each with its payment (SETTLE-66)."""
    bill = BillFactory(workshop=member.workshop, job_card__labour=Decimal("43000"))
    PaymentFactory(workshop=member.workshop, bill=bill, amount=Decimal("40000"))

    def add_row():
        cancelled = BillFactory(
            workshop=member.workshop,
            job_card=bill.job_card,
            discount=Decimal("3000"),
            settled_at=timezone.now() - timedelta(hours=1),
            cancelled_at=timezone.now(),
            cancelled_by=member.user,
            cancel_reason="Settled the wrong car",
        )
        PaymentFactory(workshop=member.workshop, bill=cancelled, amount=Decimal("40000"))

    keys = {"key": bill.job_card_id, "bill_key": bill.pk}
    return reverse("billing:cancel_bill", kwargs=keys), add_row


def card_rows(name, whole=False):
    """A job card's page, or its bill's, with its rows: the concerns, and the jobs, one of each
    kind: done, with an amount of a crore with paise, not done and not priced, and for later. So the
    bill page has something to settle, names each concern and each job not done in Before you settle
    (SETTLE-10), and says what its total leaves out (SETTLE-76). With whole, the car is on hold with
    its step, has a VIN, and its last visit ended No charge with a job not done, so the hold, Copy
    and the follow-up note with both its buttons are counted here, and measured by the accessibility
    test, which makes its pages this way (JOB-66, JOB-67, FOLLOW-4, FOLLOW-6)."""

    def rows(member):
        card = JobCardFactory(
            workshop=member.workshop,
            labour=Decimal("43000"),
            hold=HoldReason.PARTS if whole else "",
            car__vin="WBA8E9C50GK123456" if whole else "",
        )
        if whole:
            JobCardStepFactory(
                workshop=member.workshop,
                job_card=card,
                kind=StepKind.ON_HOLD,
                hold=HoldReason.PARTS,
            )
            a_last_visit(member, card.car)

        def add_row():
            ConcernFactory(workshop=member.workshop, job_card=card)
            common = {"workshop": member.workshop, "job_card": card}
            # Done, so the bill and its PDF print it too (JOB-69).
            JobLineFactory(done=True, amount=Decimal("11248650.55"), **common)
            JobLineFactory(**common)
            JobLineFactory(put_off=True, **common)

        return reverse(name, kwargs={"key": card.pk}), add_row

    return rows


def a_last_visit(member, car, days_ago=30):
    """The car's last visit, ended No charge with its reason, and a job it left not done, so
    the car's next card shows the follow-up note (FOLLOW-4)."""
    last = JobCardFactory(
        workshop=member.workshop,
        car=car,
        status=JobCardStatus.NO_CHARGE,
        admitted_date=timezone.localdate() - timedelta(days=days_ago),
    )
    JobCardStepFactory(
        workshop=member.workshop,
        job_card=last,
        kind=StepKind.NO_CHARGE,
        reason="Free check. Charge 1,000 on the next visit",
    )
    JobLineFactory(workshop=member.workshop, job_card=last, text="Front brake disc replacement")
    return last


def no_charge_rows(member):
    """No charge's page: the job card with its question open, which comes only on a card that
    comes to 0 (NOCHARGE-3), with its rows: a job not done, which the question counts, and a done
    one that nobody priced, which it names (NOCHARGE-5)."""
    card = JobCardFactory(workshop=member.workshop, labour=Decimal("0"))

    def add_row():
        ConcernFactory(workshop=member.workshop, job_card=card)
        JobLineFactory(workshop=member.workshop, job_card=card)
        JobLineFactory(workshop=member.workshop, job_card=card, done=True)

    return reverse("jobs:no_charge", kwargs={"key": card.pk}), add_row


def undo_no_charge_rows(member):
    """Undo No charge's page: a No charge card, locked, with its reason, who and when, and the
    undo's question open (NOCHARGE-7, NOCHARGE-11), with its rows. So the accessibility test
    measures a locked card too."""
    card = JobCardFactory(workshop=member.workshop, status=JobCardStatus.NO_CHARGE)
    JobCardStepFactory(
        workshop=member.workshop,
        job_card=card,
        kind=StepKind.NO_CHARGE,
        reason="Free check, normal for this model",
    )

    def add_row():
        ConcernFactory(workshop=member.workshop, job_card=card)
        common = {"workshop": member.workshop, "job_card": card}
        JobLineFactory(done=True, amount=Decimal("0"), **common)
        JobLineFactory(put_off=True, **common)

    return reverse("jobs:undo_no_charge", kwargs={"key": card.pk}), add_row


def shop_rows(name, *, has_cash=True, **keys):
    """The Spare shops list, with a shop turned on and one turned off for each row, each with all
    a card shows (SHOP-13, SHOP-15): its figures, a crore with paise as a big workshop has, and a
    part not priced; money to pay to the first, and an advance with the other. Cash purchase stands
    after them, or the tap that makes it while there is none (SHOP-68). New shop's address shows the
    list too, with its card open, and so does that tap's (SIGN-38)."""

    def rows(member):
        if has_cash:
            bought_parts(add_cash_purchase(member.workshop))

        def add_row():
            for is_active in (True, False):
                shop = ShopFactory(
                    workshop=member.workshop,
                    phone="9000000002",
                    address="MG Road, Kochi",
                    is_active=is_active,
                )
                bought_parts(shop)
                money_moved(shop, "1048650.50" if is_active else "22497301.15")

        return reverse(name, kwargs=keys), add_row

    return rows


def money_moved(shop, amount, **more):
    """What was paid to a shop, with a note: a payment with the discount saved with it, one row
    under Payments, and a discount saved alone."""
    common = {"workshop": shop.workshop, "shop": shop, "note": "Weekly collection", **more}
    payment = ShopPaymentFactory(amount=Decimal(amount), **common)
    ShopDiscountFactory(id=payment.pk, amount=Decimal("1000.50"), **common)
    ShopDiscountFactory(amount=Decimal("250"), **common)


def bought_parts(shop):
    """Two parts bought from a shop, as its page and Parts in hand show them: one received, of a
    crore with paise, so the accessibility test, which makes its pages this way, measures the
    figures a big workshop has; and one on the way, not priced, each with what it was for."""
    common = {"workshop": shop.workshop, "shop": shop, "ordered_for": "BMW X5 KL00AA0001"}
    ShopPartFactory(
        name="Front brake pads, set", shop_price=Decimal("11248650.55"), quantity=1, **common
    )
    return ShopPartFactory(
        name="Wiper blades, front pair", shop_price=None, received_on=None, **common
    )


def on_both_lists(shop):
    """The same shop with an account on the other list too, and something to pay there: for a stock
    shop's other account, also a part with no price yet. So its page names that account, and its
    paper says that the other one is there (STOCK-16, STOCK-61)."""
    if shop.kind == ShopKind.STOCK:
        bought_parts(ShopFactory(workshop=shop.workshop, name=shop.name))
    else:
        there = ShopFactory(workshop=shop.workshop, stock=True, name=shop.name)
        bought_goods(there, ProductFactory(workshop=shop.workshop))
    return shop


def shop_page_rows(member):
    """A shop's page, with its parts of this year (SHOP-46) and its payments: each row leaves one
    more part paid, so every paid mark shows, with one part paid in part (SHOP-63). The shop has an
    account on the other list too (STOCK-16)."""
    shop = on_both_lists(
        ShopFactory(workshop=member.workshop, phone="9000000002", address="MG Road, Kochi")
    )

    def add_row():
        bought_parts(shop)
        ShopPartFactory(workshop=shop.workshop, shop=shop, shop_price=Decimal("0"))
        money_moved(shop, "7500000.50")

    return reverse("suppliers:shop", kwargs={"key": shop.pk}), add_row


def payments_rows(member):
    """A shop's payments and discounts, through their card's own address, so over the shop's page
    (SHOP-47): for each row two typed now, and two typed long ago, which only an owner may still
    delete, so Office reads why in place of the button (CHANGE-12)."""
    shop = ShopFactory(workshop=member.workshop)

    def add_row():
        money_moved(shop, "11248650.55")
        money_moved(shop, "700", typed_at=timezone.now() - timedelta(days=9))

    return reverse("suppliers:payments", kwargs={"key": shop.pk}), add_row


def statement_rows(name):
    """A shop's statement of this month, or its PDF: what stood before it, with a part not priced,
    then for each row two parts, a payment and a discount. The payment leaves an advance, so its
    word under the figure shows too (SHOP-72, SHOP-84). Its other account has a paper of its own,
    and this one says so (STOCK-61)."""

    def rows(member):
        shop = on_both_lists(ShopFactory(workshop=member.workshop))
        long_ago = timezone.localdate() - timedelta(days=40)
        for price in (Decimal("48475"), None):
            ShopPartFactory(
                workshop=member.workshop, shop=shop, shop_price=price, ordered_on=long_ago
            )

        def add_row():
            bought_parts(shop)
            money_moved(shop, "11348650.55")

        return f"{reverse(name, kwargs={'key': shop.pk})}?period=this_month", add_row

    return rows


def parts_in_hand_rows(name, **keys):
    """Parts in hand, with a shop and its parts for each row (SHOP-35), every second one turned
    off (SHOP-14), and Cash purchase with its own, so Add a part asks how a part is paid (SHOP-69).
    Add a part's address shows the page too, with that card open (SIGN-38)."""

    def rows(member):
        added = itertools.count()
        bought_parts(add_cash_purchase(member.workshop))

        def add_row():
            is_active = next(added) % 2 == 0
            bought_parts(ShopFactory(workshop=member.workshop, is_active=is_active))

        return reverse(name, kwargs=keys), add_row

    return rows


def part_card_rows(member):
    """A part's card over its shop's page, through the card's own address, with the page's rows
    behind it (SHOP-38): one not priced, at Cash purchase, whose card asks how it was paid too
    (SHOP-69)."""
    shop = add_cash_purchase(member.workshop)
    part = ShopPartFactory(workshop=member.workshop, shop=shop, shop_price=None)
    keys = {"key": part.pk, "change_key": uuid.uuid7()}
    address = reverse("suppliers:change_part", kwargs=keys)
    return f"{address}?back={shop.pk}", lambda: bought_parts(shop)


def bought_goods(shop, *products):
    """A purchase from a stock shop, with a line for each product and one of it free, as its page
    shows it: its bill's number and its date, and under the lines all that a bill may have, a
    transport charge, a credit, GST, and parts for a car, which are owed elsewhere (STOCK-24). So a
    change of it opens with every box, and with a crore with paise the accessibility test measures
    the figures a big workshop has (STOCK-17)."""
    common = {"workshop": shop.workshop}
    amount, charge, credit = Decimal("11248650.55"), Decimal("1250.50"), Decimal("98500.50")
    lines = amount * len(products)
    gst = gst_of(lines + charge, USUAL_GST)
    total = (lines + charge + gst - credit).quantize(Decimal("1"))
    purchase = PurchaseFactory(
        shop=shop,
        bill_number="INV/26-27/004521",
        bill_date=timezone.localdate(),
        total=total,
        bill_total=total + Decimal("1048650"),
        gst=gst,
        other_charge=charge,
        discount=credit,
        **common,
    )
    for product in products:
        for paid in (amount, Decimal("0")):
            PurchaseLineFactory(
                purchase=purchase,
                movement__product=product,
                movement__quantity=Decimal("1048.5"),
                amount=paid,
                **common,
            )
    return purchase


def stock_shops_rows(name, **keys):
    """The Stock shops list, with a shop turned on and one turned off for each row, each with all a
    card shows (STOCK-15): its products, its figures, and money to pay or an advance."""

    def rows(member):
        def add_row():
            for is_active in (True, False):
                shop = ShopFactory(
                    workshop=member.workshop,
                    stock=True,
                    phone="9000000002",
                    address="MG Road, Kochi",
                    is_active=is_active,
                )
                bought_goods(shop, *ProductFactory.create_batch(2, workshop=member.workshop))
                money_moved(shop, "1048650.50" if is_active else "32497301.15")

        return reverse(name, kwargs=keys), add_row

    return rows


def stock_shop_page_rows(member):
    """A stock shop's page, with its purchases of this year, its payments (STOCK-17), and the line
    of its other account (STOCK-16). What is paid ends inside a purchase, so one is part paid and
    the later ones are not paid (SHOP-63)."""
    shop = on_both_lists(ShopFactory(workshop=member.workshop, stock=True, phone="9000000002"))

    def add_row():
        bought_goods(shop, *ProductFactory.create_batch(2, workshop=member.workshop))
        money_moved(shop, "7500000.50")

    return reverse("suppliers:stock_shop", kwargs={"key": shop.pk}), add_row


def stock_shop_statement_rows(name):
    """A stock shop's statement of this month, or its PDF (STOCK-31): what stood before it, then for
    each row a purchase of one row and one that goes on in a second, a payment and a discount."""

    def rows(member):
        shop = on_both_lists(ShopFactory(workshop=member.workshop, stock=True))
        long_ago = timezone.localdate() - timedelta(days=40)
        PurchaseFactory(workshop=member.workshop, shop=shop, bill_date=long_ago)

        def add_row():
            for many in (2, 6):
                bought_goods(shop, *ProductFactory.create_batch(many, workshop=member.workshop))
            money_moved(shop, "11248650.55")

        return f"{reverse(name, kwargs={'key': shop.pk})}?period=this_month", add_row

    return rows


def stock_shop_payments_rows(member):
    """A stock shop's payments and discounts, as a spare shop's (STOCK-17)."""
    shop = ShopFactory(workshop=member.workshop, stock=True)
    address = reverse("suppliers:stock_shop_payments", kwargs={"key": shop.pk})
    return address, lambda: money_moved(shop, "11248650.55")


def new_purchase_rows(member):
    """New purchase, with one more product that this shop brings for each row, beside its last price
    (STOCK-22, STOCK-23), and what is to pay before it (STOCK-60)."""
    shop = ShopFactory(workshop=member.workshop, stock=True)
    keys = {"key": shop.pk, "new_key": uuid.uuid7()}

    def add_row():
        bought_goods(shop, ProductFactory(workshop=member.workshop))

    return reverse("suppliers:new_purchase", kwargs=keys), add_row


def saved_purchase_rows(name):
    """A purchase's change, or the question that deletes it, with one more product on it for each
    row. Each was bought before, so its last price shows (STOCK-23). And each was counted on the
    bill's day, before the bill was typed: a change shows that question with its answer (STOCK-64),
    and the delete says what the count holds (STOCK-48)."""

    def rows(member):
        shop = ShopFactory(workshop=member.workshop, stock=True)
        purchase = bought_goods(shop, ProductFactory(workshop=member.workshop))

        def add_row():
            product = ProductFactory(workshop=member.workshop)
            bought_goods(shop, product)
            PurchaseLineFactory(
                workshop=member.workshop, purchase=purchase, movement__product=product
            )
            counted_differently(member.workshop, product, start_of(timezone.localdate()))

        keys = {"key": purchase.pk, "change_key": uuid.uuid7()}
        return f"{reverse(name, kwargs=keys)}?back={shop.pk}", add_row

    return rows


#: The most a money column holds.
WIDEST_PRICE = Decimal("9999999999.99")


def one_that_went_up(member, **more):
    """A product sold at the widest price, bought once before that was typed, and twice a moment
    ago, dearer each time and up to the widest price too, so it is marked Cost went up (STOCK-52). 3
    of it are on the shelf."""
    product = ProductFactory(
        workshop=member.workshop,
        selling_price=WIDEST_PRICE,
        selling_price_typed_by=member.user,
        selling_price_typed_at=timezone.now() - timedelta(days=10),
        **more,
    )
    for ago, price in ((timedelta(days=20), 2), (timedelta(minutes=2), 3), (timedelta(0), None)):
        StockMovementFactory(
            workshop=member.workshop,
            product=product,
            quantity=1,
            cost=price or WIDEST_PRICE,
            happened_at=timezone.now() - ago,
        )
    return product


def stocked_category(member):
    """What adds one category to the Stock list, with a product in each state a row shows: full,
    with the widest number, so the accessibility test measures it; low, with a cost that went up to
    the widest price too (STOCK-52); none left and below zero; and one turned off (STOCK-5,
    STOCK-14)."""
    common = {"workshop": member.workshop}
    widest = Decimal("999999.99")

    def add_row():
        category = CategoryFactory(**common)
        one_that_went_up(member, category=category, usually_kept=widest)
        full, _none, below = ProductFactory.create_batch(
            3, category=category, usually_kept=widest, **common
        )
        StockMovementFactory(product=full, quantity=widest, **common)
        StockMovementFactory(product=below, used=True, quantity=widest, **common)
        ProductFactory(category=category, is_active=False, **common)

    return add_row


def stock_rows(name, **keys):
    """The Stock list, or a page that shows it through the address of a card (SIGN-38)."""
    return lambda member: (reverse(name, kwargs=keys), stocked_category(member))


def category_names_rows(member):
    """What a product's Category box offers: one more name with each product of a new category
    (NAME-25)."""
    return reverse("inventory:category_names"), lambda: ProductFactory(workshop=member.workshop)


def offered_rows(name, factory, column):
    """What a box offers for a word that is on no ready list: one more of the workshop's own names
    with each row, typed twice, up to the 8 that the box shows (NAME-1, NAME-2)."""

    def rows(member):
        numbers = itertools.count(1)

        def add_row():
            typed = f"Qz noise {next(numbers)}"
            factory.create_batch(2, workshop=member.workshop, **{column: typed})

        return f"{reverse(name)}?box=qz", add_row

    return rows


def counted_differently(workshop, product, moment):
    """A count that was not what the system said, with its reason and the person who counted
    (STOCK-12)."""
    StockMovementFactory(
        workshop=workshop,
        product=product,
        counted=True,
        quantity=Decimal("3"),
        said=Decimal("4.5"),
        reason="Used in the workshop, not on a job card",
        happened_at=moment,
    )


def product_page_rows(member):
    """A product's page, with its prices, the widest one too, and why its cost went up (STOCK-51,
    STOCK-52); and its stock history: for each row goods that came with a purchase, which names its
    shop, some that were used, and a count that differed (STOCK-13)."""
    product = one_that_went_up(member)
    common = {"workshop": member.workshop, "product": product}
    hours = itertools.count(1)

    def add_row():
        moment = timezone.now() - timedelta(hours=next(hours))
        StockMovementFactory(quantity=Decimal("999999.99"), happened_at=moment, **common)
        PurchaseLineFactory(
            workshop=member.workshop, movement__product=product, movement__happened_at=moment
        )
        StockMovementFactory(used=True, happened_at=moment, **common)
        counted_differently(member.workshop, product, moment)

    return reverse("inventory:product", kwargs={"key": product.pk}), add_row


def count_history_rows(member):
    """Count history, with a count of another product by another person for each row (STOCK-56)."""

    def add_row():
        product = ProductFactory(workshop=member.workshop)
        counted_differently(member.workshop, product, timezone.now())

    return reverse("inventory:count_history"), add_row


#: Each page that shows rows. The function gets a signed-in owner's membership, and
#: answers with the page's address and a function that adds one row to it.
WITH_ROWS = {
    "accounts:logins_and_devices": logins_rows,
    "staff:list": staff_list_rows,
    "jobs:live_board": live_board_rows,
    "jobs:hold": hold_page_rows,
    "jobs:completed_list": completed_list_rows,
    "jobs:undo_completion": undo_page_rows,
    "jobs:follow_up_list": follow_up_list_rows,
    "jobs:not_coming_back": not_coming_back_rows,
    "jobs:edit": card_rows("jobs:edit", whole=True),
    "jobs:no_charge": no_charge_rows,
    "jobs:undo_no_charge": undo_no_charge_rows,
    "billing:bill": card_rows("billing:bill"),
    "billing:bill_pdf": card_rows("billing:bill_pdf"),
    "billing:paid_bills": paid_bills_rows,
    "billing:discount_audit": discount_audit_rows,
    "billing:change_payments": settled_bill_rows,
    "billing:cancel_bill": cancel_page_rows,
    "inventory:stock_list": stock_rows("inventory:stock_list"),
    "inventory:new_product": stock_rows("inventory:new_product", key=uuid.uuid7()),
    "inventory:change_category": stock_rows("inventory:change_category"),
    "inventory:category_names": category_names_rows,
    "jobs:concern_names": offered_rows("jobs:concern_names", ConcernFactory, "text"),
    "jobs:job_names": offered_rows("jobs:job_names", JobLineFactory, "text"),
    "suppliers:part_names": offered_rows("suppliers:part_names", ShopPartFactory, "name"),
    "inventory:product": product_page_rows,
    "inventory:count_history": count_history_rows,
    "suppliers:spare_shops": shop_rows("suppliers:spare_shops"),
    "suppliers:new_shop": shop_rows("suppliers:new_shop", key=uuid.uuid7()),
    "suppliers:add_cash_purchase": shop_rows("suppliers:add_cash_purchase", has_cash=False),
    "suppliers:shop": shop_page_rows,
    "suppliers:parts_in_hand": parts_in_hand_rows("suppliers:parts_in_hand"),
    "suppliers:add_part": parts_in_hand_rows("suppliers:add_part", key=uuid.uuid7()),
    "suppliers:payments": payments_rows,
    "suppliers:statement": statement_rows("suppliers:statement"),
    "suppliers:statement_pdf": statement_rows("suppliers:statement_pdf"),
    "suppliers:change_part": part_card_rows,
    "suppliers:stock_shops": stock_shops_rows("suppliers:stock_shops"),
    "suppliers:new_stock_shop": stock_shops_rows("suppliers:new_stock_shop", key=uuid.uuid7()),
    "suppliers:stock_shop": stock_shop_page_rows,
    "suppliers:stock_shop_payments": stock_shop_payments_rows,
    "suppliers:stock_shop_statement": stock_shop_statement_rows("suppliers:stock_shop_statement"),
    "suppliers:stock_shop_statement_pdf": stock_shop_statement_rows(
        "suppliers:stock_shop_statement_pdf"
    ),
    "suppliers:new_purchase": new_purchase_rows,
    "suppliers:change_purchase": saved_purchase_rows("suppliers:change_purchase"),
    "suppliers:delete_purchase": saved_purchase_rows("suppliers:delete_purchase"),
}


def queries_of(client, address, headers=None):
    """The SQL of one visit to this page, and the page."""
    with CaptureQueriesContext(connection) as queries:
        response = client.get(address, headers=headers)
    assert response.status_code == 200, f"{address} answered {response.status_code}."
    return [query["sql"] for query in queries.captured_queries], response.content


def assert_same_queries(client, address, add_row, headers=None):
    """The page makes the same number of queries with a few rows and with many."""
    for _ in range(FEW):
        add_row()
    few, few_page = queries_of(client, address, headers)
    for _ in range(MANY - FEW):
        add_row()
    many, many_page = queries_of(client, address, headers)

    # So a row added where the page never looks cannot pass for a good page.
    assert len(many_page) > len(few_page), f"The new rows never reached {address}."
    assert len(many) == len(few), (
        f"{address} made {len(few)} queries with {FEW} rows and {len(many)} with {MANY}:\n"
        + "\n".join(many)
    )


def test_every_page_says_whether_it_shows_rows():
    assert PAGES, "The walk found no page."
    assert sorted(NO_ROWS | WITH_ROWS.keys()) == PAGES
    assert not NO_ROWS & WITH_ROWS.keys()


@pytest.mark.django_db
@pytest.mark.parametrize("name", sorted(WITH_ROWS))
def test_a_longer_list_means_no_more_queries(client, name):
    member = MembershipFactory(owner=True)
    client.force_login(member.user)

    address, add_row = WITH_ROWS[name](member)

    assert_same_queries(client, address, add_row)


@pytest.mark.django_db
def test_name_20_a_card_with_many_words_to_check_makes_no_more_queries(client):
    """The words of all its jobs are asked about together."""
    member = MembershipFactory(owner=True)
    client.force_login(member.user)
    card = JobCardFactory(workshop=member.workshop)
    wrong = itertools.cycle("abcdefghijklmnopqrstuvwxyz")

    def add_row():
        JobLineFactory(
            workshop=member.workshop, job_card=card, text=f"Frnt brak pad qz{next(wrong)}"
        )

    assert_same_queries(client, reverse("jobs:edit", kwargs={"key": card.pk}), add_row)


@pytest.mark.django_db
def test_the_board_with_a_search_makes_no_more_queries(client):
    """A search reads the same list of the floor (BOARD-30, BOARD-31). Every car the rows
    function adds has a plate of the factory's, KL00AA and four digits, so the search finds
    them all."""
    member = MembershipFactory(owner=True)
    client.force_login(member.user)

    address = reverse("jobs:live_board") + "?search=kl00aa"

    assert_same_queries(client, address, board_cars(member))


@pytest.mark.django_db
def test_the_boards_answer_to_a_search_as_it_is_typed_makes_no_more_queries(client):
    """The board under its head, which htmx asks for as the search is typed, reads the same
    list of the floor (BOARD-30, BOARD-32)."""
    member = MembershipFactory(owner=True)
    client.force_login(member.user)

    address = reverse("jobs:live_board") + "?search=kl00aa"

    assert_same_queries(client, address, board_cars(member), headers={"HX-Request": "true"})


@pytest.mark.django_db
def test_the_completed_list_with_a_search_makes_no_more_queries(client):
    """A search reads the same list (COMPLETED-24, COMPLETED-31). Every car the rows function
    adds has a plate of the factory's, KL00AA and four digits, so the search finds them all."""
    member = MembershipFactory(owner=True)
    client.force_login(member.user)

    address = reverse("jobs:completed_list") + "?search=kl00aa"

    assert_same_queries(client, address, completed_cars(member))


@pytest.mark.django_db
def test_the_completed_lists_answer_to_a_search_as_it_is_typed_makes_no_more_queries(client):
    """The list under its head, which htmx asks for as the search is typed (COMPLETED-25,
    COMPLETED-31)."""
    member = MembershipFactory(owner=True)
    client.force_login(member.user)

    address = reverse("jobs:completed_list") + "?search=kl00aa"

    assert_same_queries(client, address, completed_cars(member), headers={"HX-Request": "true"})


@pytest.mark.django_db
def test_the_follow_up_list_with_a_search_makes_no_more_queries(client):
    """A search reads the same list (FOLLOW-11, FOLLOW-16). Every car the rows function adds has
    a plate of the factory's, KL00AA and four digits, so the search finds them all."""
    member = MembershipFactory(owner=True)
    client.force_login(member.user)

    address = reverse("jobs:follow_up_list") + "?search=kl00aa"

    assert_same_queries(client, address, follow_up_cars(member))


@pytest.mark.django_db
def test_the_follow_up_lists_answer_to_a_search_as_it_is_typed_makes_no_more_queries(client):
    """The list under its head, which htmx asks for as the search is typed (FOLLOW-11,
    FOLLOW-16)."""
    member = MembershipFactory(owner=True)
    client.force_login(member.user)

    address = reverse("jobs:follow_up_list") + "?search=kl00aa"

    assert_same_queries(client, address, follow_up_cars(member), headers={"HX-Request": "true"})


@pytest.mark.django_db
def test_follow_16_the_note_costs_a_job_card_the_same_queries_whatever_the_cars_history(client):
    """The note reads the car's last visit and the jobs it left not done, however many visits
    the car had before and however many jobs they left (FOLLOW-16)."""
    member = MembershipFactory(owner=True)
    client.force_login(member.user)
    card = JobCardFactory(workshop=member.workshop)
    last = a_last_visit(member, card.car, days_ago=1)
    days = itertools.count(2)

    def add_row():
        older = JobCardFactory(
            workshop=member.workshop,
            car=card.car,
            status=JobCardStatus.SETTLED,
            admitted_date=timezone.localdate() - timedelta(days=next(days)),
        )
        JobLineFactory(workshop=member.workshop, job_card=older)
        JobLineFactory(workshop=member.workshop, job_card=last)

    assert_same_queries(client, reverse("jobs:edit", kwargs={"key": card.pk}), add_row)


@pytest.mark.django_db
def test_paid_bills_with_a_period_and_a_search_makes_no_more_queries(client):
    """A search reads the same bills, joined to their cards and cars (PAID-9, PAID-24). Every
    bill the rows function adds has a car of the factory's, KL00AA and four digits."""
    member = MembershipFactory(owner=True)
    client.force_login(member.user)

    address = reverse("billing:paid_bills") + "?period=all_time&search=kl00aa"

    assert_same_queries(client, address, paid_bills_rows(member)[1])


@pytest.mark.django_db
def test_paid_bills_answer_to_a_search_as_it_is_typed_makes_no_more_queries(client):
    """The list under its head, with the period's rows again, which htmx asks for as the search
    is typed (PAID-9, PERIOD-14, PAID-24)."""
    member = MembershipFactory(owner=True)
    client.force_login(member.user)

    address = reverse("billing:paid_bills") + "?period=all_time&search=kl00aa"
    rows = paid_bills_rows(member)[1]

    assert_same_queries(client, address, rows, headers={"HX-Request": "true"})


@pytest.mark.django_db
@pytest.mark.parametrize("asked", ["?show=low", "?show=below", "?show=rose", "?search=product"])
@pytest.mark.parametrize("headers", [None, {"HX-Request": "true"}])
def test_the_stock_list_by_a_chip_or_a_search_makes_no_more_queries(client, asked, headers):
    """Each reads the same list (STOCK-53), and so does the answer htmx asks for as the search is
    typed. Every product the rows function adds is a Product of the factory's."""
    member = MembershipFactory(owner=True)
    client.force_login(member.user)

    address = reverse("inventory:stock_list") + asked

    assert_same_queries(client, address, stocked_category(member), headers=headers)


# Planted pages, to prove the check catches what it must. They are public: they only
# test the check and show nothing private.


@login_not_required
def one_query_for_all_rows(request):
    return HttpResponse(", ".join(branch.name for branch in Branch.objects.order_by("name")))


@login_not_required
def one_query_for_each_row(request):
    keys = Branch.objects.values_list("pk", flat=True)
    return HttpResponse(", ".join(Branch.objects.get(pk=key).name for key in keys))


@login_not_required
def rows_never_shown(request):
    return HttpResponse("No rows here.")


urlpatterns = [
    path("good/", one_query_for_all_rows),
    path("bad/", one_query_for_each_row),
    path("empty/", rows_never_shown),
]


@pytest.mark.django_db
@pytest.mark.urls(__name__)
def test_a_page_with_one_query_for_all_rows_passes(client):
    assert_same_queries(client, "/good/", BranchFactory)


@pytest.mark.django_db
@pytest.mark.urls(__name__)
def test_a_page_with_one_query_for_each_row_is_caught(client):
    with pytest.raises(AssertionError, match="made 3 queries with 2 rows and 13 with 12"):
        assert_same_queries(client, "/bad/", BranchFactory)


@pytest.mark.django_db
@pytest.mark.urls(__name__)
def test_rows_that_never_reach_the_page_are_caught(client):
    with pytest.raises(AssertionError, match="never reached"):
        assert_same_queries(client, "/empty/", BranchFactory)


@pytest.mark.django_db
@pytest.mark.urls(__name__)
def test_a_page_that_is_refused_is_caught(client):
    with pytest.raises(AssertionError, match="answered 404"):
        assert_same_queries(client, "/no-such-page/", BranchFactory)


def a_long_bill(member, lines, days_ago=0):
    """What New purchase sends for a bill of so many days ago with so many products, each counted
    30 days ago and bought before, so the page has a last price and a count to read for each."""
    shop = ShopFactory(workshop=member.workshop, stock=True)
    dated = timezone.localdate() - timedelta(days=days_ago)
    sent = dict.fromkeys(("bill_number", "charge", "discount", "gst"), "")
    sent |= {"bill_date": dated.isoformat(), "total": str(1000 * lines)}
    for product in ProductFactory.create_batch(lines, workshop=member.workshop):
        StockMovementFactory(
            workshop=member.workshop,
            product=product,
            counted=True,
            happened_at=timezone.now() - timedelta(days=30),
        )
        PurchaseLineFactory(workshop=member.workshop, movement__product=product)
        row = uuid.uuid7()
        sent |= {f"row-{row}": product.pk, f"quantity-{row}": "2", f"amount-{row}": "1000"}
    keys = {"key": shop.pk, "new_key": uuid.uuid7()}
    return reverse("suppliers:new_purchase", kwargs=keys), sent


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("ask", "answer"), [("?do=read", 200), ("", 302)], ids=["as it is typed", "as it is saved"]
)
def test_stock_23_a_long_bill_costs_no_more_queries_than_a_short_one(client, ask, answer):
    """The figures under a bill are asked for with each figure typed (STOCK-23), and its save locks,
    checks and writes every line at once (STOCK-57)."""
    member = MembershipFactory(owner=True)
    client.force_login(member.user)
    counts = []
    for lines in (FEW, MANY):
        address, sent = a_long_bill(member, lines)
        headers = {"HX-Request": "true"} if ask else None
        with CaptureQueriesContext(connection) as queries:
            response = client.post(address + ask, sent, headers=headers)
        assert response.status_code == answer, response.text
        counts.append(len(queries))

    few, many = counts
    assert few == many


@pytest.mark.django_db
def test_stock_11_a_long_bill_whose_products_were_all_counted_since_costs_no_more_queries(client):
    """A count then asks under each row, as the bill is typed and on the page that comes back, and
    the notice of the save names each product (STOCK-37, STOCK-48)."""
    member = MembershipFactory(owner=True)
    client.force_login(member.user)
    counts = []
    for lines in (FEW, MANY):
        address, sent = a_long_bill(member, lines, days_ago=40)
        found, asked = [], ""
        for ask, headers, answer in (
            ("?do=read", {"HX-Request": "true"}, 200),
            ("", None, 200),
            ("", None, 302),
        ):
            abouts = dict(re.findall(r'name="(count-about-[^"]+)" value="([^"]+)"', asked))
            picked = {name.replace("about-", ""): "before" for name in abouts}
            assert len(abouts) == (lines if answer == 302 else 0)
            with CaptureQueriesContext(connection) as queries:
                response = client.post(address + ask, sent | abouts | picked, headers=headers)
            assert response.status_code == answer, response.text
            asked = response.text if not ask else ""
            found.append(len(queries))
        counts.append(found)

    few, many = counts
    assert few == many
