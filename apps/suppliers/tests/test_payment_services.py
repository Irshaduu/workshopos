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
    ShopDiscountFactory,
    ShopFactory,
    ShopPartFactory,
    ShopPaymentFactory,
)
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


def pays(member, shop, *what, key=None, seen="0", **more):
    """Pays a shop as its page does, after its question spoke of this advance."""
    return pay_shop(
        member.workshop,
        here(member),
        shop.pk,
        key or uuid.uuid7(),
        member.user,
        typed(*what, **more),
        advance_seen=None if seen is None else Decimal(seen),
    )


def refused(send):
    """The words a save was refused with, by box; nothing is saved."""
    with pytest.raises(ValidationError) as caught:
        send()
    error = caught.value
    return error.message_dict if hasattr(error, "error_dict") else error.messages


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
    for amount in ("0.01", "22150"):
        check = check_pay(office.workshop, here(office), office.user, shop, typed(amount))
        assert (check.advance, check.money.to_pay) == (0, 22150)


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

    check = check_pay(office.workshop, here(office), office.user, shop, typed(amount))

    assert check.advance == Decimal(advance)
    pays(office, shop, amount, seen=advance)
    assert money(office, shop).advance == Decimal(advance)


@pytest.mark.parametrize("seen", [None, "0", "2849.99"])
def test_shop_52_an_advance_the_question_did_not_speak_of_is_asked_again(office, shop, seen):
    with pytest.raises(PayMoved):
        pays(office, shop, "25000", seen=seen)

    assert payments(shop) == []


def test_shop_52_two_people_paying_one_shop_never_make_an_advance_nobody_saw(office, owner, shop):
    # Both saw 22,150 to pay, and no advance.
    pays(owner, shop, "22000")

    with pytest.raises(PayMoved):
        pays(office, shop, "22000")

    assert [payment.typed_by for payment in payments(shop)] == [owner.user]


def test_shop_52_a_balance_that_moved_and_leaves_the_question_the_same_is_not_asked_again(
    office, shop
):
    # Someone priced another part while the question was open: 22,000 is still less than is to pay.
    owed(shop, "5000")

    pays(office, shop, "22000")

    assert money(office, shop).to_pay == 5150


# The discount.


@pytest.mark.parametrize(
    ("amount", "discount", "words"),
    [
        pytest.param(
            "22000",
            "150.50",
            "The amount and the discount come to 22,150.50, more than the 22,150 to pay. Lower one "
            "of them.",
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
    for thread in threads:
        thread.join()

    assert sorted(answers) == ["refused", "saved"]
    assert [record.amount for record in discounts(shop)] == [60]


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
    pay_shop(*common, first, advance_seen=Decimal("0"))

    with pytest.raises(KeyUsed):
        pay_shop(*common, replace(first, **other), advance_seen=Decimal("0"))

    assert (len(payments(shop)), len(discounts(shop))) == (1, 1)


def test_shop_54_a_used_key_whose_discount_was_deleted_since_is_no_repeat(office, shop):
    key = uuid.uuid7()
    pays(office, shop, "22000", "150", key=key)
    deletes(office, delete_discount, key)

    with pytest.raises(KeyUsed):
        pays(office, shop, "22000", "150", key=key)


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
    for thread in threads:
        thread.join()

    assert answers[0] == answers[1]
    assert (len(payments(shop)), len(discounts(shop))) == (1, 1)


# A shop turned off.


def test_shop_12_a_turned_off_shop_is_not_paid_and_nothing_of_it_is_deleted(owner):
    shop = ShopFactory(workshop=owner.workshop, is_active=False)
    common = {"workshop": shop.workshop, "shop": shop}
    payment, discount = ShopPaymentFactory(**common), ShopDiscountFactory(**common)

    for save in (
        lambda: pays(owner, shop, "100", seen="1200"),
        lambda: deletes(owner, delete_payment, payment.pk),
        lambda: deletes(owner, delete_discount, discount.pk),
    ):
        with pytest.raises(ShopTurnedOff):
            save()

    assert (payments(shop), discounts(shop)) == ([payment], [discount])


def test_shop_10_a_shop_is_turned_off_once_it_is_paid_and_with_an_advance(office, shop):
    with pytest.raises(StillToPay):
        turn_off(office.workshop, shop.pk)
    pays(office, shop, "25000", seen="2850")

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


def test_shop_60_a_discount_is_deleted_alone_and_its_payment_stays(office, shop):
    saved = pays(office, shop, "22000", "150")

    kept = deletes(office, delete_discount, saved.discount.pk)

    assert (payments(shop), discounts(shop)) == ([saved.payment], [])
    assert (kept.what, kept.label) == (ChangedRecord.SHOP_DISCOUNT, "Kochi Spares, Discount 150")
    assert figures(kept) == [
        ("given_on", timezone.localdate().isoformat(), None),
        ("amount", "150.00", None),
    ]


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
    # Dated long ago, and typed an hour ago (CHANGE-10).
    fresh = ShopPaymentFactory(
        paid_on=timezone.localdate() - timedelta(days=90),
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


def test_shop_54_and_62_a_payments_delete_is_never_taken_for_its_discounts(office, shop):
    # They have one key, so the key alone never says which of the two was deleted.
    saved = pays(office, shop, "22000", "150")
    key = uuid.uuid7()
    deletes(office, delete_payment, saved.payment.pk, key)

    with pytest.raises(Http404):
        deletes(office, delete_payment, saved.payment.pk)
    # The same change key sent for the discount: it is another change's, so nothing is deleted.
    with pytest.raises(Http404):
        deletes(office, delete_discount, saved.discount.pk, key)
    assert discounts(shop) == [saved.discount]


def test_shop_62_a_kept_delete_answers_only_for_its_own_kind(office, owner, shop):
    # The discount is gone too, deleted by someone else, so only the kind tells the two apart.
    saved = pays(office, shop, "22000", "150")
    key = uuid.uuid7()
    deletes(office, delete_payment, saved.payment.pk, key)
    deletes(owner, delete_discount, saved.discount.pk)

    with pytest.raises(Http404):
        deletes(office, delete_discount, saved.discount.pk, key)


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
    saved = pays(owner, shop, "100", "5")
    part = ShopPartFactory(workshop=shop.workshop, shop=shop)
    sends = {
        "pay": lambda: pays(owner, shop, "100"),
        "delete a payment": lambda: deletes(owner, delete_payment, saved.payment.pk),
        "delete a discount": lambda: deletes(owner, delete_discount, saved.discount.pk),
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
