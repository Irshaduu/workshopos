"""Paying a shop, its discount, and deleting them (apps/suppliers/services.py,
docs/rules/shops.md)."""

import threading
import uuid
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.http import Http404
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django.utils.formats import date_format

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.audit.models import Change, ChangedRecord
from apps.audit.services import PastTheWindow
from apps.core.money import PaymentMethod
from apps.core.tests.postgresql import wait_for_a_lock
from apps.inventory.tests.factories import ProductFactory
from apps.suppliers.models import Shop, ShopDiscount, ShopPayment
from apps.suppliers.selectors import money_of
from apps.suppliers.services import (
    PayMoved,
    ShopTurnedOff,
    StillToPay,
    TypedPay,
    check_pay,
    delete_discount,
    delete_part,
    delete_payment,
    pay_shop,
    turn_off,
)
from apps.suppliers.tests.factories import (
    PurchaseFactory,
    ShopDiscountFactory,
    ShopFactory,
    ShopPartFactory,
    ShopPaymentFactory,
)
from apps.suppliers.tests.purchases import a_bill, a_line, saved_lines
from apps.suppliers.tests.purchases import save as save_purchase
from apps.workshops.models import Branch
from apps.workshops.services import KeyUsed
from apps.workshops.tests.factories import BranchFactory


@pytest.fixture
def office(db):
    return MembershipFactory(role=Role.OFFICE)


@pytest.fixture
def owner(office):
    return MembershipFactory(owner=True, workshop=office.workshop)


@pytest.fixture
def shop(office):
    """A shop with 22,150 to pay."""
    return owed(ShopFactory(workshop=office.workshop, name="Kochi Spares"), "22150")


def owed(shop, price):
    ShopPartFactory(workshop=shop.workshop, shop=shop, shop_price=Decimal(price))
    return shop


def here(member):
    return Branch.objects.for_workshop(member.workshop).first()


def money(member, shop):
    return money_of(member.workshop, here(member), shop)


def typed(amount=None, discount=None, **more):
    """What a person typed, with today as its day unless told."""
    return TypedPay(
        paid_on=more.pop("paid_on", timezone.localdate()),
        amount=None if amount is None else Decimal(amount),
        discount=None if discount is None else Decimal(discount),
        **more,
    )


def asked(member, shop, *what, **more):
    """What Pay's question says to this person now."""
    return check_pay(member.workshop, here(member), member.user, shop, typed(*what, **more))


def pays(member, shop, *what, key=None, seen=None, **more):
    """Pays a shop as its page does: its Yes sends back all that the question said, or `seen` when
    the question was asked before something else happened."""
    if seen is None:
        try:
            seen = asked(member, shop, *what, **more).seen
        except ValidationError:
            # A refused payment has no question. The save itself refuses it, in the same words.
            seen = ""
    return pay_shop(
        member.workshop,
        here(member),
        shop.pk,
        key or uuid.uuid7(),
        member.user,
        typed(*what, **more),
        seen=seen,
    )


def refused(send):
    """The words a save was refused with, by box; nothing is saved."""
    with pytest.raises(ValidationError) as caught:
        send()
    error = caught.value
    return error.message_dict if hasattr(error, "error_dict") else error.messages


def all_done(threads):
    """Waits for each send, 20 seconds at most, so a broken lock fails and never waits for ever."""
    for thread in threads:
        thread.join(timeout=20)
    assert not any(thread.is_alive() for thread in threads), "A send still waits for a lock."


def test_shop_58_a_discount_with_a_payment_moves_no_cost(office):
    """Only what the shop's own bill takes off makes its goods cheaper (STOCK-33)."""
    workshop = office.workshop
    shop, oil = ShopFactory(workshop=workshop, stock=True), ProductFactory(workshop=workshop)
    (line,) = saved_lines(save_purchase(office, shop, a_bill(a_line(oil), total="11800")))

    pays(office, shop, "10000", discount="1800")

    assert money(office, shop).to_pay == 0
    line.movement.refresh_from_db()
    assert line.movement.cost == 11800


def payments(shop):
    return list(ShopPayment.objects.filter(shop=shop).order_by("typed_at"))


def discounts(shop):
    return list(ShopDiscount.objects.filter(shop=shop).order_by("typed_at"))


# Paying.


def test_shop_50_a_payment_is_saved_on_the_shops_running_balance(office, shop):
    day = timezone.localdate() - timedelta(days=2)

    saved = pays(
        office, shop, "22000", paid_on=day, method=PaymentMethod.UPI, note="  Weekly  collection "
    )

    payment = ShopPayment.objects.get()
    assert (saved.payment, saved.discount) == (payment, None)
    assert (payment.amount, payment.method, payment.paid_on) == (22000, "upi", day)
    assert (payment.note, payment.typed_by) == ("Weekly collection", office.user)
    assert (payment.workshop, payment.branch, payment.shop) == (office.workshop, here(office), shop)
    assert money(office, shop).to_pay == 150


def test_shop_56_and_58_a_payment_and_its_discount_are_one_save_of_two_records(office, shop):
    key = uuid.uuid7()

    pays(office, shop, "22000", "150", key=key, note="Weekly")

    (payment,), (discount,) = payments(shop), discounts(shop)
    assert (payment.pk, discount.pk) == (key, key)
    assert (payment.amount, discount.amount) == (22000, 150)
    assert payment.paid_on == discount.given_on == timezone.localdate()
    assert (payment.note, discount.note) == ("Weekly", "Weekly")
    assert payment.typed_at == discount.typed_at
    found = money(office, shop)
    # Paid is cash, with no discount in it (SHOP-55).
    assert (found.paid, found.discount, found.to_pay) == (22000, 150, 0)


def test_shop_56_a_discount_alone_is_saved_with_no_payment(office, shop):
    pays(office, shop, None, "150")

    assert payments(shop) == []
    assert [record.amount for record in discounts(shop)] == [150]


def test_shop_50_nothing_typed_is_refused(office, shop):
    assert refused(lambda: pays(office, shop)) == ["Type the amount paid, or a discount."]


def test_change_7_paying_a_shop_keeps_no_change(office, shop):
    pays(office, shop, "22000", "150")

    assert not Change.objects.exists()


# What is to pay, and the question.


def test_shop_52_a_payment_up_to_what_is_to_pay_leaves_no_advance(office, shop):
    for amount, rest in (("0.01", Decimal("22149.99")), ("22150", 0)):
        left = asked(office, shop, amount)
        assert (left.now.to_pay, left.after.to_pay) == (22150, rest)
        assert (left.after.advance, left.warns) == (0, False)


@pytest.mark.parametrize(
    ("already", "amount", "advance"),
    [
        pytest.param(None, "25000", "2850", id="more than what is to pay"),
        pytest.param("22150", "5000", "5000", id="nothing to pay"),
        pytest.param("25000", "5000", "7850", id="an advance already"),
    ],
)
def test_shop_52_a_payment_above_what_is_to_pay_says_the_advance_it_leaves(
    office, shop, already, amount, advance
):
    if already:
        ShopPaymentFactory(workshop=shop.workshop, shop=shop, amount=Decimal(already))

    left = asked(office, shop, amount)

    assert (left.after.advance, left.warns) == (Decimal(advance), True)
    pays(office, shop, amount)
    assert money(office, shop).advance == Decimal(advance)


@pytest.mark.parametrize("seen", ["", "0", "2849.99", "-2850.00"])
def test_shop_52_a_yes_that_does_not_say_all_the_question_said_is_asked_again(office, shop, seen):
    with pytest.raises(PayMoved):
        pays(office, shop, "25000", seen=seen)

    assert payments(shop) == []


def test_shop_52_and_90_the_same_payment_from_two_people_is_asked_again_with_the_first_named(
    office, owner, shop
):
    """Both read "12,150 is left" before either was saved. Without this the second was saved in
    silence, and 2,150 was to pay where 12,150 is right."""
    seen = asked(office, shop, "10000").seen
    first = pays(owner, shop, "10000").payment

    with pytest.raises(PayMoved):
        pays(office, shop, "10000", seen=seen)

    assert payments(shop) == [first]
    again = asked(office, shop, "10000")
    assert (again.like, again.after.to_pay) == (first, 2150)


def on_the_other_list(shop):
    """The same shop's account on the Stock shops list (SHOP-2)."""
    return ShopFactory(workshop=shop.workshop, name=shop.name, stock=True)


MOVES = {
    "another payment": lambda shop: ShopPaymentFactory(
        workshop=shop.workshop, shop=shop, amount=Decimal("500")
    ),
    "a discount": lambda shop: ShopDiscountFactory(workshop=shop.workshop, shop=shop),
    "a part priced": lambda shop: owed(shop, "5000"),
    "a part with no price yet": lambda shop: ShopPartFactory(
        workshop=shop.workshop, shop=shop, shop_price=None
    ),
    "the other account": lambda shop: PurchaseFactory(
        workshop=shop.workshop, shop=on_the_other_list(shop)
    ),
    "a like payment on the other list": lambda shop: ShopPaymentFactory(
        workshop=shop.workshop, shop=on_the_other_list(shop), amount=Decimal("22000")
    ),
}


@pytest.mark.parametrize("what", MOVES)
def test_shop_52_whatever_the_question_said_that_is_no_longer_true_is_asked_again(
    office, shop, what
):
    seen = asked(office, shop, "22000").seen
    MOVES[what](shop)

    with pytest.raises(PayMoved):
        pays(office, shop, "22000", seen=seen)

    assert not any(payment.typed_by == office.user for payment in payments(shop))


def test_shop_52_a_like_payment_deleted_meanwhile_is_asked_again(office, shop):
    """The question named it, so its Yes was about two payments. One is gone."""
    like = pays(office, shop, "100").payment
    seen = asked(office, shop, "100").seen
    # What is left stays the same, so only the payment it named says that something moved.
    deletes(office, delete_payment, like.pk)
    ShopPaymentFactory(workshop=shop.workshop, shop=shop, amount=Decimal("60"))
    ShopPaymentFactory(workshop=shop.workshop, shop=shop, amount=Decimal("40"))

    with pytest.raises(PayMoved):
        pays(office, shop, "100", seen=seen)


def test_shop_52_what_happens_at_another_shop_asks_nothing_again(office, shop):
    seen = asked(office, shop, "22000").seen
    other = owed(ShopFactory(workshop=office.workshop), "5000")
    pays(office, other, "22000")
    ShopPaymentFactory(
        workshop=shop.workshop, shop=shop, branch=BranchFactory(workshop=shop.workshop)
    )

    pays(office, shop, "22000", seen=seen)

    assert money(office, shop).to_pay == 150


def test_shop_89_the_save_leaves_what_the_question_said_was_left(office, shop):
    left = asked(office, shop, "22000", "150")

    pays(office, shop, "22000", "150")

    assert money(office, shop) == left.after


# The discount.


@pytest.mark.parametrize(
    ("amount", "discount", "words"),
    [
        pytest.param(
            "22000",
            "150.50",
            "The amount and the discount come to 22,150.50, more than the 22,150 to pay. Lower one "
            "of them. If both are right, save the discount first, then the amount.",
            id="with a payment",
        ),
        pytest.param(
            None, "22151", "This discount is more than the 22,150 to pay.", id="a discount alone"
        ),
    ],
)
def test_shop_57_with_a_discount_the_two_are_never_more_than_what_is_to_pay(
    office, shop, amount, discount, words
):
    assert refused(lambda: pays(office, shop, amount, discount)) == {"discount": [words]}
    assert (payments(shop), discounts(shop)) == ([], [])


def test_shop_57_the_whole_of_what_is_to_pay_may_be_let_off(office, shop):
    pays(office, shop, None, "22150")

    assert money(office, shop).to_pay == 0


@pytest.mark.parametrize("paid", ["22150", "25000"])
def test_shop_57_with_nothing_to_pay_there_is_no_discount_to_save(office, shop, paid):
    ShopPaymentFactory(workshop=shop.workshop, shop=shop, amount=Decimal(paid))

    assert refused(lambda: pays(office, shop, None, "1")) == {
        "discount": ["Nothing is to pay to this shop, so there is no discount to save."]
    }


@pytest.mark.parametrize(
    ("first", "why"),
    [
        pytest.param(
            ("12000", "150"),
            "The amount and the discount come to 12,150, more than the 10,000 to pay.",
            id="a part of it is left",
        ),
        pytest.param(
            ("22000", "150"),
            "Nothing is to pay to this shop, so there is no discount to save.",
            id="nothing is left",
        ),
    ],
)
def test_shop_57_and_90_the_same_payment_with_its_discount_says_who_saved_it_first(
    office, owner, shop, first, why
):
    """The first one took what was to pay, so the second is refused before any question can name it.
    "Lower one of them" would then have a second payment saved, with another sum."""
    seen = asked(office, shop, *first).seen
    pays(owner, shop, *first)

    who, amount = owner.user.shown_name(), f"{int(first[0]):,}"
    words = {"discount": [f"{who} already saved {amount} for this shop today. {why}"]}
    # From the row, and from a question that was open already.
    assert refused(lambda: asked(office, shop, *first)) == words
    assert refused(lambda: pays(office, shop, *first, seen=seen)) == words
    assert len(payments(shop)) == 1


@pytest.mark.django_db(transaction=True)
def test_shop_43_and_57_two_discounts_at_one_moment_never_both_pass_on_one_balance():
    office = MembershipFactory(role=Role.OFFICE)
    shop = owed(ShopFactory(workshop=office.workshop), "100")
    answers = []

    def send():
        try:
            pays(office, shop, None, "60")
            answers.append("saved")
        except ValidationError:
            answers.append("refused")
        finally:
            connection.close()

    threads = [threading.Thread(target=send) for _ in range(2)]
    with transaction.atomic():
        # The test holds the shop, so both sends start before either can be saved.
        Shop.objects.select_for_update().get(pk=shop.pk)
        for thread in threads:
            thread.start()
        wait_for_a_lock(2)
    all_done(threads)

    assert sorted(answers) == ["refused", "saved"]
    assert [record.amount for record in discounts(shop)] == [60]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("lists", ["one list", "both lists"])
def test_shop_90_one_payment_typed_by_two_people_at_one_moment_is_saved_once(lists):
    """An owner on the phone and Office at the desk, each with a page of their own, so two keys, on
    one list of the shop or one on each. Both questions were asked before either was saved, and both
    Yes come at one moment."""
    office = MembershipFactory(role=Role.OFFICE)
    owner = MembershipFactory(owner=True, workshop=office.workshop)
    shop = owed(ShopFactory(workshop=office.workshop), "47000")
    there = on_the_other_list(shop) if lists == "both lists" else shop
    pages = {office: shop, owner: there}
    seen = {member: asked(member, one, "10000").seen for member, one in pages.items()}
    answers = []

    def send(member):
        try:
            pays(member, pages[member], "10000", seen=seen[member])
            answers.append("saved")
        except PayMoved:
            answers.append("asked again")
        finally:
            connection.close()

    threads = [threading.Thread(target=send, args=[member]) for member in seen]
    with transaction.atomic():
        Shop.objects.select_for_update().get(pk=shop.pk)
        for thread in threads:
            thread.start()
        wait_for_a_lock(2)
    all_done(threads)

    assert sorted(answers) == ["asked again", "saved"]
    assert [payment.amount for payment in ShopPayment.objects.all()] == [10000]


# Its day.


def test_shop_53_a_day_in_the_future_is_refused_for_everyone(office, owner, shop):
    tomorrow = timezone.localdate() + timedelta(days=1)

    for member in (office, owner):
        assert refused(lambda member=member: pays(member, shop, "100", paid_on=tomorrow)) == {
            "paid_on": ["This day is in the future. Check the year."]
        }


def test_shop_53_office_dates_it_no_further_back_than_the_limit_and_an_owner_any_day(
    office, owner, shop
):
    today = timezone.localdate()
    earliest, older = today - timedelta(days=3), today - timedelta(days=4)

    pays(office, shop, "100", paid_on=earliest)
    assert refused(lambda: pays(office, shop, "100", "5", paid_on=older)) == {
        "paid_on": [
            f"Office can date money only up to 3 days back: {date_format(earliest)} at the "
            "earliest. Ask an owner to record an older one."
        ]
    }
    pays(owner, shop, "100", paid_on=today - timedelta(days=400))

    assert len(payments(shop)) == 2


# Saving once.


def test_shop_54_a_double_tap_saves_both_once_and_gets_the_same_answer(office, shop):
    key = uuid.uuid7()
    first = pays(office, shop, "22000", "150", key=key, note="Weekly  collection")

    again = pays(office, shop, "22000", "150", key=key, note="Weekly  collection")

    assert again == first
    assert (len(payments(shop)), len(discounts(shop))) == (1, 1)


def test_shop_54_a_repeat_is_answered_even_when_it_could_not_be_saved_now(office, shop):
    # The second copy of a send that paid everything: nothing is to pay any more, so its discount
    # would be refused; and the shop was turned off since.
    key = uuid.uuid7()
    first = pays(office, shop, "22000", "150", key=key)
    turn_off(office.workshop, shop.pk)

    assert pays(office, shop, "22000", "150", key=key) == first


@pytest.mark.parametrize(
    "other",
    [
        pytest.param({"amount": Decimal("2200")}, id="another amount"),
        pytest.param({"discount": Decimal("100")}, id="another discount"),
        pytest.param({"discount": None}, id="no discount"),
        pytest.param({"amount": None}, id="no amount"),
        pytest.param({"method": PaymentMethod.UPI}, id="another method"),
        pytest.param({"note": "Advance"}, id="another note"),
        pytest.param({"paid_on": "yesterday"}, id="another day"),
    ],
)
def test_shop_54_a_used_key_with_something_else_is_never_answered_as_saved(office, shop, other):
    key = uuid.uuid7()
    first = typed("22000", "150", note="Weekly")
    if "paid_on" in other:
        other = {"paid_on": first.paid_on - timedelta(days=1)}
    common = (office.workshop, here(office), shop.pk, key, office.user)
    seen = asked(office, shop, "22000", "150").seen
    pay_shop(*common, first, seen=seen)

    with pytest.raises(KeyUsed):
        pay_shop(*common, replace(first, **other), seen=seen)

    assert (len(payments(shop)), len(discounts(shop))) == (1, 1)


@pytest.mark.parametrize(
    ("what", "delete"), [(("22000", "150"), delete_payment), ((None, "150"), delete_discount)]
)
def test_shop_54_a_used_key_whose_entry_was_deleted_since_is_no_repeat(office, shop, what, delete):
    key = uuid.uuid7()
    pays(office, shop, *what, key=key)
    deletes(office, delete, key)

    with pytest.raises(KeyUsed):
        pays(office, shop, *what, key=key)


def test_shop_54_a_key_saved_for_another_shop_is_not_found(office, shop):
    key = uuid.uuid7()
    pays(office, shop, "100", key=key)
    other = owed(ShopFactory(workshop=office.workshop), "5000")

    with pytest.raises(Http404):
        pays(office, other, "100", key=key)
    assert payments(other) == []


def test_shop_3_another_workshops_shop_or_key_is_not_found(office, shop):
    theirs = ShopPaymentFactory()

    with pytest.raises(Http404):
        pays(office, theirs.shop, "100")
    with pytest.raises(Http404):
        pays(office, shop, "100", key=theirs.pk)
    assert payments(shop) == []


@pytest.mark.django_db(transaction=True)
def test_shop_54_one_send_twice_at_one_moment_is_saved_once():
    office = MembershipFactory(role=Role.OFFICE)
    shop = owed(ShopFactory(workshop=office.workshop), "22150")
    key = uuid.uuid7()
    answers = []

    def send():
        try:
            answers.append(pays(office, shop, "22000", "150", key=key))
        finally:
            connection.close()

    threads = [threading.Thread(target=send) for _ in range(2)]
    with transaction.atomic():
        Shop.objects.select_for_update().get(pk=shop.pk)
        for thread in threads:
            thread.start()
        wait_for_a_lock(2)
    all_done(threads)

    assert answers[0] == answers[1]
    assert (len(payments(shop)), len(discounts(shop))) == (1, 1)


# A shop turned off.


def test_shop_12_a_turned_off_shop_is_not_paid_and_nothing_of_it_is_deleted(owner):
    shop = ShopFactory(workshop=owner.workshop, is_active=False)
    common = {"workshop": shop.workshop, "shop": shop}
    payment, discount = ShopPaymentFactory(**common), ShopDiscountFactory(**common)

    for save in (
        lambda: pays(owner, shop, "100"),
        lambda: deletes(owner, delete_payment, payment.pk),
        lambda: deletes(owner, delete_discount, discount.pk),
    ):
        with pytest.raises(ShopTurnedOff):
            save()

    assert (payments(shop), discounts(shop)) == ([payment], [discount])


def test_shop_10_a_shop_is_turned_off_once_it_is_paid_and_with_an_advance(office, shop):
    with pytest.raises(StillToPay):
        turn_off(office.workshop, shop.pk)
    pays(office, shop, "25000")

    turn_off(office.workshop, shop.pk)

    shop.refresh_from_db()
    assert shop.is_active is False


# Deleting.


def deletes(member, delete, key, change_key=None, reason="Typed twice"):
    return delete(
        member.workshop,
        here(member),
        key,
        change_key or uuid.uuid7(),
        member.user,
        reason=reason,
    )


def figures(change):
    return [(figure["figure"], figure["before"], figure["after"]) for figure in change.figures]


def test_shop_60_and_62_a_deleted_payment_is_gone_and_kept_in_the_change_history(office, shop):
    day = timezone.localdate() - timedelta(days=1)
    payment = pays(office, shop, "22000", paid_on=day, note="Weekly").payment

    kept = deletes(office, delete_payment, payment.pk, reason="  Typed   twice ")

    assert payments(shop) == []
    assert money(office, shop).to_pay == 22150
    assert (kept.what, kept.record_key, kept.deleted) == (
        ChangedRecord.SHOP_PAYMENT,
        payment.pk,
        True,
    )
    assert kept.label == "Kochi Spares, Cash 22,000, Weekly"
    assert figures(kept) == [("paid_on", day.isoformat(), None), ("amount", "22000.00", None)]
    assert (kept.reason, kept.by) == ("Typed twice", office.user)


def test_shop_60_and_62_a_payment_goes_with_its_discount_and_is_kept_once(office, shop):
    saved = pays(office, shop, "22000", "150", note="Weekly")

    kept = deletes(office, delete_payment, saved.payment.pk)

    assert (payments(shop), discounts(shop)) == ([], [])
    assert money(office, shop).to_pay == 22150
    assert Change.objects.get() == kept
    assert (kept.what, kept.label) == (
        ChangedRecord.SHOP_PAYMENT,
        "Kochi Spares, Cash 22,000, Weekly",
    )
    assert figures(kept) == [
        ("paid_on", timezone.localdate().isoformat(), None),
        ("amount", "22000.00", None),
        ("discount", "150.00", None),
    ]


def test_shop_60_a_payment_typed_wrong_with_a_discount_is_put_right_to_the_rupee(office):
    """The walk of 28 December: 25,000 typed for 20,000, with 500 off. It said 26,000."""
    shop = owed(ShopFactory(workshop=office.workshop), "47000")
    wrong = pays(office, shop, "25000", "500")

    deletes(office, delete_payment, wrong.payment.pk, reason="20,000 was paid")
    pays(office, shop, "20000", "500")

    found = money(office, shop)
    assert (found.paid, found.discount, found.to_pay) == (20000, 500, 26500)


@pytest.mark.parametrize(
    ("right", "advance"),
    [
        pytest.param({"amount": "41000"}, 1000, id="the amount was wrong"),
        pytest.param({"method": PaymentMethod.UPI}, 0, id="only the method was wrong"),
    ],
)
def test_shop_57_and_60_a_repair_after_the_shop_was_paid_up_goes_the_discount_first(
    office, right, advance
):
    """Bought for 45,000: 40,000 with 500 off, then the last 4,500. Then the first was wrong. Typed
    again together, 41,000 and 500 are more than the 40,500 to pay, though both are right."""
    shop = owed(ShopFactory(workshop=office.workshop), "45000")
    wrong = pays(office, shop, "40000", "500")
    pays(office, shop, "4500")
    deletes(office, delete_payment, wrong.payment.pk, reason="Typed wrong")
    right = {"amount": "40000"} | right

    if advance:
        [why] = refused(lambda: pays(office, shop, discount="500", **right))["discount"]
        assert why.endswith("If both are right, save the discount first, then the amount.")
        pays(office, shop, None, "500")
        pays(office, shop, **right)
    else:
        pays(office, shop, discount="500", **right)

    found = money(office, shop)
    assert (found.discount, found.advance, found.to_pay) == (500, advance, 0)


def test_shop_60_a_discount_saved_alone_is_deleted_alone(office, shop):
    with_payment = pays(office, shop, "22000", "100")
    alone = pays(office, shop, None, "50").discount

    kept = deletes(office, delete_discount, alone.pk)

    assert (payments(shop), discounts(shop)) == ([with_payment.payment], [with_payment.discount])
    assert (kept.what, kept.label) == (ChangedRecord.SHOP_DISCOUNT, "Kochi Spares, Discount 50")
    assert figures(kept) == [
        ("given_on", timezone.localdate().isoformat(), None),
        ("amount", "50.00", None),
    ]


def test_shop_60_the_discount_of_a_payment_is_never_deleted_by_itself(owner, shop):
    """No page offers it, and an address typed by hand is not found, for an owner too."""
    saved = pays(owner, shop, "22000", "150")

    with pytest.raises(Http404):
        deletes(owner, delete_discount, saved.discount.pk)

    assert (payments(shop), discounts(shop)) == ([saved.payment], [saved.discount])
    assert not Change.objects.exists()


@pytest.mark.parametrize(
    ("factory", "delete", "words"),
    [
        (ShopPaymentFactory, delete_payment, "Type why this payment is deleted."),
        (ShopDiscountFactory, delete_discount, "Type why this discount is deleted."),
    ],
)
def test_shop_62_a_delete_says_why(office, shop, factory, delete, words):
    record = factory(workshop=shop.workshop, shop=shop)

    for reason in ("", "   "):
        assert refused(lambda reason=reason: deletes(office, delete, record.pk, reason=reason)) == {
            "reason": [words]
        }

    assert type(record).objects.filter(pk=record.pk).exists()
    assert not Change.objects.exists()


def test_shop_61_office_deletes_within_the_window_counted_from_when_it_was_typed(office, shop):
    now = timezone.now()
    common = {"workshop": shop.workshop, "shop": shop}
    # Dated three days ago, and typed an hour ago (CHANGE-10).
    fresh = ShopPaymentFactory(
        paid_on=timezone.localdate() - timedelta(days=3),
        typed_at=now - timedelta(hours=1),
        **common,
    )
    late = ShopDiscountFactory(typed_at=now - timedelta(hours=30), **common)

    deletes(office, delete_payment, fresh.pk)
    with pytest.raises(PastTheWindow) as refusal:
        deletes(office, delete_discount, late.pk)

    assert refusal.value.words == (
        "Typed 30 hours ago. Office can change money only within 24 hours. Ask an owner."
    )
    assert (payments(shop), discounts(shop)) == ([], [late])


@pytest.mark.parametrize(
    ("factory", "delete", "day"),
    [
        (ShopPaymentFactory, delete_payment, "paid_on"),
        (ShopDiscountFactory, delete_discount, "given_on"),
    ],
)
def test_change_21_office_never_deletes_what_office_could_not_type_again(
    office, owner, shop, factory, delete, day
):
    """An owner typed it this morning for a day 10 days back. Deleted by Office it could not be
    typed again, and the shop's figure would stay wrong until an owner came."""
    dated = timezone.localdate() - timedelta(days=10)
    record = factory(workshop=shop.workshop, shop=shop, typed_by=owner.user, **{day: dated})

    with pytest.raises(PastTheWindow) as refusal:
        deletes(office, delete, record.pk)
    assert refusal.value.words == (
        f"Dated {date_format(dated)}. Office can type or delete money only up to 3 days back. Ask "
        "an owner."
    )
    assert not Change.objects.exists()

    deletes(owner, delete, record.pk)
    assert not type(record).objects.exists()


def test_shop_61_an_owner_deletes_at_any_time_and_it_is_kept(owner, shop):
    payment = ShopPaymentFactory(
        workshop=shop.workshop, shop=shop, typed_at=timezone.now() - timedelta(days=400)
    )

    deletes(owner, delete_payment, payment.pk)

    assert payments(shop) == []
    assert Change.objects.get().by == owner.user


def test_shop_62_a_delete_sent_twice_is_kept_once_and_gets_the_same_answer(office, shop):
    payment = pays(office, shop, "100").payment
    key = uuid.uuid7()
    first = deletes(office, delete_payment, payment.pk, key)

    assert deletes(office, delete_payment, payment.pk, key) == first
    assert Change.objects.count() == 1


def test_shop_62_a_used_delete_key_with_another_reason_is_no_repeat(office, shop):
    payment = pays(office, shop, "100").payment
    key = uuid.uuid7()
    deletes(office, delete_payment, payment.pk, key)

    with pytest.raises(Http404):
        deletes(office, delete_payment, payment.pk, key, reason="The wrong shop")
    assert Change.objects.get().reason == "Typed twice"


def test_shop_82_a_payment_someone_else_deleted_is_not_found(office, owner, shop):
    payment = pays(office, shop, "100").payment
    deletes(owner, delete_payment, payment.pk)

    with pytest.raises(Http404):
        deletes(office, delete_payment, payment.pk)
    assert Change.objects.count() == 1


def test_shop_54_and_62_a_kept_delete_answers_only_for_its_own_kind(office, shop):
    # The two have one key, so the key alone never says which of them was deleted.
    saved = pays(office, shop, "22000", "150")
    key = uuid.uuid7()
    kept = deletes(office, delete_payment, saved.payment.pk, key)

    with pytest.raises(Http404):
        deletes(office, delete_discount, saved.discount.pk, key)

    assert Change.objects.get() == kept


def test_shop_62_the_same_change_key_for_another_payment_deletes_nothing(office, shop):
    first, second = pays(office, shop, "100").payment, pays(office, shop, "200").payment
    key = uuid.uuid7()
    deletes(office, delete_payment, first.pk, key)

    with pytest.raises(Http404):
        deletes(office, delete_payment, second.pk, key)

    assert payments(shop) == [second]


@pytest.mark.parametrize("factory", [ShopPaymentFactory, ShopDiscountFactory])
def test_shop_62_one_with_a_long_malayalam_note_is_deleted_like_any(owner, shop, factory):
    record = factory(workshop=shop.workshop, shop=shop, note="\u0d15\u0d4d" * 127)
    delete = delete_payment if factory is ShopPaymentFactory else delete_discount

    deletes(owner, delete, record.pk)

    assert not type(record).objects.filter(pk=record.pk).exists()
    assert Change.objects.get().deleted


@pytest.mark.parametrize("what", [("22000",), ("2200",), (None, "150")])
def test_shop_54_a_key_whose_payment_was_deleted_since_never_saves_again(office, shop, what):
    key = uuid.uuid7()
    pays(office, shop, "22000", key=key)
    deletes(office, delete_payment, key)

    with pytest.raises(KeyUsed):
        pays(office, shop, *what, key=key)

    assert payments(shop) == []


@pytest.mark.parametrize("where", ["another branch", "another workshop"])
def test_shop_3_a_payment_elsewhere_is_not_found_and_stays(owner, where):
    there = {"workshop": owner.workshop, "branch": BranchFactory(workshop=owner.workshop)}
    records = [
        factory(**(there if where == "another branch" else {}))
        for factory in (ShopPaymentFactory, ShopDiscountFactory)
    ]

    for record, delete in zip(records, (delete_payment, delete_discount), strict=True):
        with pytest.raises(Http404):
            deletes(owner, delete, record.pk)
        assert type(record).objects.filter(pk=record.pk).exists()


# The shop's row is locked first.


@pytest.mark.parametrize("save", ["pay", "delete a payment", "delete a discount", "delete a part"])
def test_shop_43_every_change_that_moves_the_balance_locks_the_shops_row_first(owner, shop, save):
    saved, alone = pays(owner, shop, "100", "5"), pays(owner, shop, None, "5")
    part = ShopPartFactory(workshop=shop.workshop, shop=shop)
    sends = {
        "pay": lambda: pays(owner, shop, "100"),
        "delete a payment": lambda: deletes(owner, delete_payment, saved.payment.pk),
        "delete a discount": lambda: deletes(owner, delete_discount, alone.discount.pk),
        "delete a part": lambda: deletes(owner, delete_part, part.pk),
    }

    with CaptureQueriesContext(connection) as queries:
        sends[save]()

    locks = [query["sql"] for query in queries.captured_queries if "FOR UPDATE" in query["sql"]]
    assert 'FROM "suppliers_shop" ' in locks[0]
    changes = [
        place
        for place, query in enumerate(queries.captured_queries)
        if query["sql"].startswith(("INSERT", "DELETE", "UPDATE"))
    ]
    first_lock = next(
        place
        for place, query in enumerate(queries.captured_queries)
        if "FOR UPDATE" in query["sql"]
    )
    assert changes and first_lock < changes[0]
