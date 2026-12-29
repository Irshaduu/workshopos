"""Cash purchase, the ready-made shop for parts paid on the spot, and the payment that belongs to
each part there (docs/rules/shops.md, SHOP-66 to SHOP-71). Its pages:
test_cash_purchase_pages.py."""

import threading
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.http import Http404
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.functional import Promise

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.audit.models import Change
from apps.audit.services import PastTheWindow
from apps.core.money import PaymentMethod
from apps.core.periods import Period, chosen_period
from apps.core.tests.postgresql import refused_by_postgresql, wait_for_a_lock
from apps.suppliers.models import Shop, ShopKind, ShopPart, ShopPayment
from apps.suppliers.selectors import (
    SHOP_FIRST_PERIOD,
    SHOP_PERIODS,
    HistoryAsk,
    history_of,
    money_of,
    shops_for,
    shops_to_choose,
)
from apps.suppliers.services import (
    PartChanged,
    TypedPay,
    add_cash_purchase,
    add_part,
    add_shop,
    change_part,
    change_shop,
    delete_part,
    delete_payment,
    pay_shop,
    turn_off,
    turn_on,
)
from apps.suppliers.tests.factories import (
    ShopDiscountFactory,
    ShopFactory,
    ShopPartFactory,
    ShopPaymentFactory,
    card_as,
)
from apps.workshops.models import Branch
from apps.workshops.services import KeyUsed
from apps.workshops.tests.factories import BranchFactory, WorkshopFactory

#: What a shop typed with Cash purchase's name is refused with.
NOT_THIS_NAME = (
    "Cash purchase is the name of a ready-made shop, for what is paid on the spot. "
    "Give this shop another name."
)


@pytest.fixture
def office(db):
    return MembershipFactory(role=Role.OFFICE)


@pytest.fixture
def owner(office):
    return MembershipFactory(owner=True, workshop=office.workshop)


@pytest.fixture
def cash(office):
    return add_cash_purchase(office.workshop)


def here(member):
    return Branch.objects.for_workshop(member.workshop).first()


def ago(days):
    return timezone.localdate() - timedelta(days=days)


def added(member, shop, price=None, *, key=None, **typed):
    """Adds a part, one of it ordered today unless told, at this price."""
    right = {"name": "Headlight bulb", "quantity": Decimal("1"), "ordered_on": ago(0)}
    price = None if price is None else Decimal(price)
    return add_part(
        member.workshop,
        here(member),
        key or uuid.uuid7(),
        member.user,
        shop=shop,
        shop_price=price,
        **right | typed,
    )


def priced(
    member,
    part,
    price,
    *,
    key=None,
    reason="",
    method=None,
    opened=None,
    **changes,
):
    """Types a part's price on its card, which opened with the part as it is now unless told. Paid
    by opens on how it was paid, or on Cash, and `method` chooses another."""
    part.refresh_from_db()
    opened = opened or card_as(part)
    changes["shop_price"] = None if price is None else Decimal(price)
    if method is not None:
        changes["method"] = method
    return change_part(
        member.workshop,
        here(member),
        part.pk,
        key or uuid.uuid7(),
        member.user,
        typed=opened | changes,
        opened=opened,
        reason=reason,
    )


def money(member, shop):
    return money_of(member.workshop, here(member), shop)


def amounts(shop):
    return list(
        ShopPayment.objects.filter(shop=shop).order_by("typed_at").values_list("amount", flat=True)
    )


# The shop itself.


def test_shop_66_and_68_a_workshop_has_one_however_often_it_is_asked_for(office):
    first = add_cash_purchase(office.workshop)

    assert add_cash_purchase(office.workshop) == first
    assert Shop.objects.for_workshop(office.workshop).get() == first
    assert (first.name, first.is_cash_purchase, first.is_active) == ("Cash purchase", True, True)


def test_shop_66_each_workshop_has_its_own(office):
    other = add_cash_purchase(WorkshopFactory())

    mine = add_cash_purchase(office.workshop)

    assert mine != other
    assert mine.workshop == office.workshop


@pytest.mark.django_db(transaction=True)
def test_shop_66_asked_for_by_two_people_at_one_moment_it_is_made_once():
    workshop = WorkshopFactory()
    answers = []

    def ask():
        try:
            answers.append(add_cash_purchase(workshop))
        finally:
            connection.close()

    second = threading.Thread(target=ask)
    with transaction.atomic():
        first = add_cash_purchase(workshop)
        second.start()
        # It waits for the name the first one is about to take.
        wait_for_a_lock()
    second.join()

    assert answers == [first]


@pytest.mark.parametrize(
    "changed",
    [{"name": "Paid in cash"}, {"phone": "9000000001"}, {"address": "Kochi"}, {"is_active": False}],
)
def test_shop_67_postgresql_keeps_it_as_it_was_made(cash, changed):
    refused_by_postgresql(
        lambda: Shop.objects.filter(pk=cash.pk).update(**changed),
        "suppliers_shop_cash_purchase_ready_made",
    )


def test_shop_66_postgresql_holds_one_for_each_workshop(cash):
    refused_by_postgresql(
        lambda: ShopFactory(workshop=cash.workshop, cash_purchase=True), "suppliers_shop_name_once"
    )


@pytest.mark.parametrize("name", ["Cash purchase", "  cash   PURCHASE "])
@pytest.mark.parametrize("made_already", [True, False])
def test_shop_67_no_typed_shop_takes_its_name(office, name, made_already):
    if made_already:
        add_cash_purchase(office.workshop)
    typed = ShopFactory(workshop=office.workshop, name="Kochi Spares")

    for save in (
        lambda: add_shop(office.workshop, uuid.uuid7(), kind=ShopKind.SPARE, name=name),
        lambda: change_shop(office.workshop, typed.pk, changes={"name": name}),
    ):
        with pytest.raises(ValidationError) as refused:
            save()
        # The first words are the ones the box shows.
        assert refused.value.messages[0] == NOT_THIS_NAME


def test_shop_67_postgresql_keeps_its_name_from_any_other_shop(office):
    shop = ShopFactory(workshop=office.workshop)

    refused_by_postgresql(
        lambda: Shop.objects.filter(pk=shop.pk).update(name="CASH purchase"),
        "suppliers_shop_cash_purchase_ready_made",
    )


@pytest.mark.parametrize(
    "save",
    [
        lambda workshop, key: change_shop(workshop, key, changes={"phone": "9000000001"}),
        turn_off,
        turn_on,
    ],
)
def test_shop_67_it_is_never_changed_and_never_turned_off(cash, save):
    with pytest.raises(Http404):
        save(cash.workshop, cash.pk)

    cash.refresh_from_db()
    assert (cash.phone, cash.is_active) == ("", True)


def test_shop_67_its_shown_name_is_a_word_of_the_code_and_any_others_is_as_typed(cash):
    assert isinstance(cash.shown_name(), Promise)
    assert str(cash.shown_name()) == "Cash purchase"
    assert ShopFactory(workshop=cash.workshop, name="Kochi Spares").shown_name() == "Kochi Spares"


# A part paid as it is saved.


def test_shop_69_a_part_with_a_price_saves_its_payment_with_it(office, cash):
    key = uuid.uuid7()

    part = added(office, cash, "40.50", key=key, quantity=Decimal("3"), ordered_on=ago(2))

    payment = ShopPayment.objects.get()
    assert (payment.pk, payment.part, payment.shop) == (key, part, cash)
    assert (payment.workshop, payment.branch) == (office.workshop, here(office))
    # Its amount, on the day it was ordered, in cash, with the part's name as its note.
    assert payment.amount == part.amount == Decimal("121.50")
    assert (payment.paid_on, payment.method, payment.note) == (ago(2), "cash", "Headlight bulb")
    assert payment.typed_by == office.user
    assert money(office, cash).balance == 0


def test_shop_69_it_is_paid_by_the_method_chosen(office, cash):
    added(office, cash, "250", method=PaymentMethod.UPI)

    assert ShopPayment.objects.get().method == "upi"


@pytest.mark.parametrize("price", [None, "0"])
def test_shop_69_a_part_not_priced_or_free_has_no_payment(office, cash, price):
    added(office, cash, price)

    assert amounts(cash) == []


def test_shop_69_at_any_other_shop_a_part_is_never_paid_as_it_is_saved(office):
    shop = ShopFactory(workshop=office.workshop)

    part = added(office, shop, "250", method=PaymentMethod.UPI)
    later = added(office, shop)
    priced(office, later, "100", method=PaymentMethod.UPI)

    assert amounts(shop) == []
    assert money(office, shop).to_pay == part.amount + 100


def test_shop_69_a_part_sent_twice_is_paid_once_and_another_way_to_pay_is_no_repeat(office, cash):
    key = uuid.uuid7()

    first = added(office, cash, "250", key=key)
    again = added(office, cash, "250", key=key)
    with pytest.raises(KeyUsed):
        added(office, cash, "250", key=key, method=PaymentMethod.UPI)

    assert again == first
    assert ShopPayment.objects.get().method == "cash"


def test_shop_69_a_part_added_with_no_price_is_paid_when_its_price_is_first_typed(office, cash):
    floor = MembershipFactory(role=Role.FLOOR, workshop=office.workshop)
    part = added(floor, cash, ordered_on=ago(1))
    key = uuid.uuid7()

    priced(office, part, "180", key=key, method=PaymentMethod.UPI)

    payment = ShopPayment.objects.get()
    assert (payment.pk, payment.part, payment.amount, payment.paid_on) == (key, part, 180, ago(1))
    assert (payment.method, payment.note, payment.typed_by) == (
        "upi",
        "Headlight bulb",
        office.user,
    )
    # Typing the first price is no change of money (CHANGE-7).
    assert not Change.objects.exists()


def test_shop_69_the_payment_is_of_the_part_as_this_save_leaves_it(office, cash):
    part = added(office, cash, ordered_on=ago(3))

    priced(office, part, "90", quantity=Decimal("2"), name="Fog lamp bulb", ordered_on=ago(1))

    payment = ShopPayment.objects.get()
    assert (payment.amount, payment.paid_on, payment.note) == (180, ago(1), "Fog lamp bulb")


def test_shop_69_a_first_price_sent_twice_is_paid_once(office, cash):
    part = added(office, cash)
    key = uuid.uuid7()
    # The second tap's card opened with no price, as the first one's did.
    opened = card_as(part)

    first = priced(office, part, "180", key=key)
    again = priced(office, part, "180", key=key, opened=opened)

    assert again == first
    assert amounts(cash) == [180]


@pytest.mark.parametrize(
    "other",
    [
        pytest.param({"method": PaymentMethod.UPI}, id="another way to pay"),
        pytest.param({"price": "200"}, id="another price"),
        pytest.param({"price": "180", "name": "Fog lamp bulb"}, id="another name"),
        pytest.param({"price": None}, id="its price put back"),
    ],
)
def test_shop_69_a_first_price_sent_again_with_something_else_is_never_answered_as_saved(
    office, cash, other
):
    part = added(office, cash)
    key = uuid.uuid7()
    opened = card_as(part)
    priced(office, part, "180", key=key)

    with pytest.raises(PartChanged):
        priced(office, part, other.pop("price", "180"), key=key, opened=opened, **other)

    payment = ShopPayment.objects.get()
    assert (payment.amount, payment.method, payment.note) == (180, "cash", "Headlight bulb")


@pytest.mark.parametrize("before", [None, "0"])
def test_shop_69_two_people_pricing_one_part_never_both_think_they_paid_it(
    office, owner, cash, before
):
    # The same price, but each typed how it was paid, so the second is shown the part as it is now.
    part = added(office, cash, before)
    opened = card_as(part)
    priced(owner, part, "180", reason="Not free")

    with pytest.raises(PartChanged):
        priced(office, part, "180", opened=opened, reason="Not free", method=PaymentMethod.UPI)

    assert ShopPayment.objects.get().method == "cash"


def test_shop_33_another_way_to_pay_with_no_price_never_hides_a_box_put_back(office, cash):
    # Nothing is paid, so Paid by says nothing yet. An old card, with its name put back, must not be
    # answered as saved because that box alone is new.
    part = added(office, cash)
    opened = card_as(part)
    priced(office, part, None, opened=opened, name="Wiper relay")

    with pytest.raises(PartChanged):
        priced(office, part, None, opened=opened, method=PaymentMethod.UPI)

    part.refresh_from_db()
    assert part.name == "Wiper relay"


def test_shop_69_another_box_of_a_part_not_priced_pays_nothing(office, cash):
    part = added(office, cash)

    priced(office, part, None, name="Fog lamp bulb")

    assert amounts(cash) == []


def test_shop_69_a_free_part_given_a_price_later_is_paid_then(office, cash):
    part = added(office, cash, "0")

    priced(office, part, "180", reason="It was not free", method=PaymentMethod.UPI)

    payment = ShopPayment.objects.get()
    assert (payment.part, payment.amount, payment.method) == (part, 180, "upi")


def test_shop_69_a_free_parts_price_sent_again_is_compared_whole(office, cash):
    # Its price is a change with a reason, and a payment with its method: both must be the same.
    part = added(office, cash, "0")
    sent = {"key": uuid.uuid7(), "opened": card_as(part)}
    first = priced(office, part, "180", reason="Not free", **sent)

    assert priced(office, part, "180", reason="Not free", **sent) == first
    for other in ({"reason": "Typed wrong"}, {"reason": "Not free", "method": PaymentMethod.UPI}):
        with pytest.raises(PartChanged):
            priced(office, part, "180", **sent, **other)

    assert ShopPayment.objects.get().method == "cash"


# Its day.


def day_refused(refused):
    """Whether a save was refused beside Ordered, with the earliest day and who can."""
    assert refused.value.message_dict == {
        "ordered_on": [
            f"Office can date money only up to 3 days back: {date_format(ago(3))} at the "
            "earliest. Ask an owner to record an older one."
        ]
    }


@pytest.mark.parametrize("price", [None, "0", "180"])
@pytest.mark.parametrize("save", ["added", "changed"])
def test_shop_70_a_day_office_types_past_its_limit_saves_nothing_and_an_owners_saves_all(
    office, owner, cash, save, price
):
    # Priced or not: it is the payment's day, whoever types the price, and whenever.
    part = None if save == "added" else added(office, cash)

    def saved_by(member):
        if part is None:
            return added(member, cash, price, ordered_on=ago(4))
        return priced(member, part, price, ordered_on=ago(4))

    with pytest.raises(ValidationError) as refused:
        saved_by(office)

    day_refused(refused)
    # The whole save, so never a part with no payment.
    assert not ShopPart.objects.filter(ordered_on=ago(4)).exists()
    assert not ShopPart.objects.filter(shop_price__isnull=False).exists()
    assert amounts(cash) == []

    saved_by(owner)

    assert ShopPart.objects.get().ordered_on == ago(4)
    paid = [payment.paid_on for payment in ShopPayment.objects.all()]
    assert paid == ([ago(4)] if price == "180" else [])


def test_shop_70_floor_too_types_no_day_past_the_limit_there(office, cash):
    floor = MembershipFactory(role=Role.FLOOR, workshop=office.workshop)

    with pytest.raises(ValidationError) as refused:
        added(floor, cash, ordered_on=ago(4))

    day_refused(refused)


def waiting(cash, *, by, days):
    """A part not priced, ordered and typed that many days ago by this person."""
    return ShopPartFactory(
        workshop=cash.workshop,
        shop=cash,
        shop_price=None,
        ordered_on=ago(days),
        received_on=None,
        typed_by=by.user,
        typed_at=timezone.now() - timedelta(days=days),
    )


def test_shop_70_a_part_waits_for_its_price_as_long_as_it_needs(office, cash):
    """Floor types a part the day it is bought, and Office prices it when the paper comes, days
    later. The day was right when it was typed, so nobody has to move it to get the price in."""
    floor = MembershipFactory(role=Role.FLOOR, workshop=office.workshop)
    part = waiting(cash, by=floor, days=20)

    priced(office, part, "180")

    assert ShopPayment.objects.get().paid_on == ago(20)


@pytest.mark.parametrize("typist", ["office", "owner"])
def test_shop_70_a_day_moved_later_is_judged_as_of_now_whoever_typed_the_part(
    office, owner, cash, typist
):
    # Else Office would pass the limit in two saves: the day first, then the price.
    part = waiting(cash, by=office if typist == "office" else owner, days=20)

    for price in (None, "180"):
        with pytest.raises(ValidationError) as refused:
            priced(office, part, price, ordered_on=ago(22))
        day_refused(refused)

    part.refresh_from_db()
    assert (part.ordered_on, part.shop_price) == (ago(20), None)
    # A day within the limit is fine, and then the price asks nothing more about it.
    priced(office, part, None, ordered_on=ago(1))
    priced(office, part, "180")
    assert ShopPayment.objects.get().paid_on == ago(1)


def test_shop_27_at_any_other_shop_a_parts_day_is_no_money_day(office):
    shop = ShopFactory(workshop=office.workshop)

    part = added(office, shop, "180", ordered_on=ago(30))
    priced(office, part, "180", ordered_on=ago(60))

    part.refresh_from_db()
    assert part.ordered_on == ago(60)


# The payment follows its part.


@pytest.mark.parametrize(
    ("typed", "paid"),
    [
        pytest.param({"price": "150"}, 300, id="another price"),
        pytest.param({"price": "180", "quantity": Decimal("5")}, 900, id="another quantity"),
    ],
)
def test_shop_71_a_new_amount_is_what_was_paid_and_is_kept_once(office, cash, typed, paid):
    part = added(office, cash, "180", quantity=Decimal("2"), method=PaymentMethod.UPI)
    payment = ShopPayment.objects.get()

    priced(office, part, typed.pop("price"), reason="The paper says so", **typed)

    now = ShopPayment.objects.get()
    assert (now.pk, now.amount) == (payment.pk, paid)
    # Who paid it, how, and on which day stay as they were.
    assert (now.method, now.paid_on, now.typed_at) == ("upi", payment.paid_on, payment.typed_at)
    assert money(office, cash).balance == 0
    change = Change.objects.get()
    assert (change.what, change.record_key) == ("shop_part", part.pk)
    # With how it was paid. Its day did not move, so it is not there (CHANGE-4).
    assert figures(change)[-2:] == [
        ("amount", "360.00", f"{paid}.00"),
        ("upi", "360.00", f"{paid}.00"),
    ]


def figures(change):
    """A kept change's figures, shorter to read: name, before, after."""
    return [(figure["figure"], figure["before"], figure["after"]) for figure in change.figures]


def test_shop_71_a_wrong_way_to_pay_is_put_right_with_why_and_kept(office, cash):
    part = added(office, cash, "180")
    payment = ShopPayment.objects.get()

    with pytest.raises(ValidationError) as refused:
        priced(office, part, "180", method=PaymentMethod.UPI)
    assert refused.value.message_dict == {"reason": ["Type why it changes."]}
    priced(office, part, "180", method=PaymentMethod.UPI, reason="It was UPI")

    now = ShopPayment.objects.get()
    assert (now.pk, now.amount, now.method) == (payment.pk, 180, "upi")
    assert (now.paid_on, now.typed_at) == (payment.paid_on, payment.typed_at)
    assert figures(Change.objects.get()) == [
        ("cash", "180.00", None),
        ("upi", None, "180.00"),
    ]


@pytest.mark.parametrize("typed", [{"price": "150"}, {"method": PaymentMethod.CARD}])
def test_shop_82_how_a_part_was_paid_is_money_so_two_people_never_undo_each_other(
    office, owner, cash, typed
):
    part = added(office, cash, "180")
    opened = card_as(part)
    priced(owner, part, "180", method=PaymentMethod.UPI, reason="It was UPI")

    with pytest.raises(PartChanged):
        priced(office, part, typed.get("price", "180"), **typed_rest(typed), opened=opened)

    payment = ShopPayment.objects.get()
    assert (payment.amount, payment.method) == (180, "upi")


def typed_rest(typed):
    return {"reason": "Typed wrong"} | {name: typed[name] for name in typed if name != "price"}


def test_shop_71_a_new_name_is_its_payments_note_too(office, cash):
    part = added(office, cash, "180")

    priced(office, part, "180", name="Fog lamp bulb")

    assert ShopPayment.objects.get().note == "Fog lamp bulb"


def test_shop_71_a_price_emptied_takes_its_payment_away_and_typed_again_pays_again(office, cash):
    part = added(office, cash, "180", ordered_on=ago(2))

    priced(office, part, None, reason="Wrong part")
    assert amounts(cash) == []
    # Kept with the day and the way it was paid, because nothing else holds them any more.
    assert figures(Change.objects.get()) == [
        ("shop_price", "180.00", None),
        ("amount", "180.00", None),
        ("paid_on", ago(2).isoformat(), None),
        ("cash", "180.00", None),
    ]

    priced(office, part, "200", method=PaymentMethod.UPI)
    payment = ShopPayment.objects.get()
    assert (payment.part, payment.amount, payment.method) == (part, 200, "upi")


def test_shop_71_a_deleted_part_goes_with_its_payment_and_is_kept_once(office, cash):
    part, other = added(office, cash, "180"), added(office, cash, "75")
    place = (office.workshop, here(office), part.pk, uuid.uuid7(), office.user)

    delete_part(*place, reason="Typed twice")

    assert ShopPart.objects.get() == other
    assert amounts(cash) == [75]
    kept = Change.objects.get()
    assert (kept.what, kept.deleted) == ("shop_part", True)
    assert figures(kept) == [
        ("ordered_on", ago(0).isoformat(), None),
        ("amount", "180.00", None),
        ("paid_on", ago(0).isoformat(), None),
        ("cash", "180.00", None),
    ]


def test_shop_71_its_payment_is_never_deleted_alone_not_even_by_an_owner(owner, cash):
    added(owner, cash, "180")
    payment = ShopPayment.objects.get()
    place = (owner.workshop, here(owner), payment.pk, uuid.uuid7(), owner.user)

    with pytest.raises(PastTheWindow) as refused:
        delete_payment(*place, reason="Not paid")

    assert refused.value.words == "Paid with its part. Change or delete the part instead."
    assert amounts(cash) == [180]


def test_shop_71_the_day_of_a_part_paid_there_stays(office, cash):
    # A card that opened before the part was priced still holds the day's box.
    part = added(office, cash, "180")

    with pytest.raises(PartChanged):
        priced(office, part, "180", ordered_on=ago(1))

    part.refresh_from_db()
    assert part.ordered_on == ShopPayment.objects.get().paid_on == ago(0)


def in_the_past(cash, hours):
    """As if the payments there were typed this many hours ago."""
    ShopPayment.objects.filter(shop=cash).update(typed_at=timezone.now() - timedelta(hours=hours))


@pytest.mark.parametrize(
    "save", ["another price", "a price emptied", "another way to pay", "the part deleted"]
)
def test_shop_71_office_changes_that_money_only_within_the_window_and_an_owner_any_time(
    office, owner, cash, save
):
    part = added(office, cash, "180")
    in_the_past(cash, hours=30)

    def saved_by(member):
        if save == "the part deleted":
            place = (member.workshop, here(member), part.pk, uuid.uuid7(), member.user)
            return delete_part(*place, reason="Typed twice")
        if save == "another way to pay":
            return priced(member, part, "180", method=PaymentMethod.UPI, reason="Wrong")
        return priced(member, part, "150" if save == "another price" else None, reason="Wrong")

    with pytest.raises(PastTheWindow) as refused:
        saved_by(office)
    assert refused.value.words == (
        "Its price was typed 30 hours ago. Office can change money only within 24 hours. Ask an "
        "owner."
    )
    assert amounts(cash) == [180]
    assert ShopPayment.objects.get().method == "cash"
    assert not Change.objects.exists()

    saved_by(owner)
    left = [(payment.amount, payment.method) for payment in ShopPayment.objects.all()]
    assert left == {"another price": [(150, "cash")], "another way to pay": [(180, "upi")]}.get(
        save, []
    )


def test_change_21_office_never_deletes_a_part_whose_payment_could_not_be_typed_again(
    office, owner, cash
):
    """An owner added it today for a day 10 days back. Its new price keeps that day, so Office may
    still put it right in the window; its delete takes the payment with it."""
    part = added(owner, cash, "180", ordered_on=ago(10))
    place = (part.pk, uuid.uuid7())

    with pytest.raises(PastTheWindow) as refused:
        delete_part(office.workshop, here(office), *place, office.user, reason="Typed twice")
    assert refused.value.words == (
        f"Dated {date_format(ago(10))}. Office can type or delete money only up to 3 days back. "
        "Ask an owner."
    )
    priced(office, part, "150", reason="The paper says so")
    assert amounts(cash) == [150]

    delete_part(owner.workshop, here(owner), *place, owner.user, reason="Typed twice")
    assert (ShopPart.objects.count(), amounts(cash)) == (0, [])


@pytest.mark.parametrize("price", [None, "180"], ids=["not priced", "its price emptied first"])
def test_change_21_and_shop_70_a_part_with_no_price_there_asks_its_day_too(
    office, owner, cash, price
):
    """Its day is a money day before its price comes too, so Office could not add it again. And a
    price emptied first is no way round the refusal."""
    part = added(owner, cash, price, ordered_on=ago(10))
    if price:
        priced(office, part, None, reason="Typed twice")
    assert amounts(cash) == []
    place = (part.pk, uuid.uuid7())

    with pytest.raises(PastTheWindow) as refused:
        delete_part(office.workshop, here(office), *place, office.user, reason="Typed twice")
    assert refused.value.words.startswith(f"Dated {date_format(ago(10))}.")

    delete_part(owner.workshop, here(owner), *place, owner.user, reason="Typed twice")
    assert not ShopPart.objects.exists()


def test_change_21_office_deletes_a_part_with_no_price_there_of_a_day_it_may_date(office, cash):
    part = added(office, cash, None, ordered_on=ago(3))
    ShopPart.objects.update(typed_at=timezone.now() - timedelta(hours=60))

    delete_part(
        office.workshop, here(office), part.pk, uuid.uuid7(), office.user, reason="Not needed"
    )

    assert not ShopPart.objects.exists()


def test_shop_71_the_window_never_holds_what_is_no_money(office, cash):
    part = added(office, cash, "180")
    in_the_past(cash, hours=30)

    priced(office, part, "180", name="Fog lamp bulb", ordered_for="BMW X5")

    part.refresh_from_db()
    assert (part.name, part.ordered_for) == ("Fog lamp bulb", "BMW X5")


def test_change_19_at_any_other_shop_no_window_holds_a_parts_price(office):
    part = added(office, ShopFactory(workshop=office.workshop), "180")
    ShopPart.objects.update(typed_at=timezone.now() - timedelta(days=30))

    priced(office, part, "150", reason="The paper says so")

    part.refresh_from_db()
    assert part.shop_price == 150


def test_shop_71_nothing_is_ever_to_pay_there(office, cash):
    added(office, cash, "180")
    typed = TypedPay(paid_on=ago(0), amount=Decimal("5"))
    place = (office.workshop, here(office), cash.pk, uuid.uuid7(), office.user)

    with pytest.raises(Http404):
        pay_shop(*place, typed, seen="")

    assert amounts(cash) == [180]


# What PostgreSQL holds.


def test_shop_69_postgresql_holds_one_payment_for_a_part_and_keeps_its_part(office, cash):
    part = added(office, cash, "180")
    common = {"workshop": cash.workshop, "shop": cash, "part": part}

    refused_by_postgresql(lambda: ShopPaymentFactory(**common), "part_id")
    refused_by_postgresql(
        lambda: ShopPart.objects.filter(pk=part.pk)._raw_delete("default"),
        "suppliers_shoppayment_part_id",
    )


def test_shop_3_postgresql_keeps_a_payment_in_its_parts_branch(office, cash):
    part = added(office, cash)
    there = BranchFactory(workshop=office.workshop)

    refused_by_postgresql(
        lambda: ShopPaymentFactory(workshop=cash.workshop, branch=there, shop=cash, part=part),
        "suppliers_shoppayment_part_same_branch",
    )


@pytest.mark.parametrize("record", [ShopPaymentFactory, ShopDiscountFactory])
def test_shop_69_another_records_key_is_never_taken_for_the_parts_own(office, cash, record):
    """Only an address typed by hand can hold it. A part that only looks paid is never saved, and no
    discount of another shop becomes one entry with its payment, which nobody could delete."""
    shop = cash if record is ShopPaymentFactory else ShopFactory(workshop=office.workshop)
    other = record(workshop=office.workshop, shop=shop, amount=Decimal("5"))
    part = added(office, cash)

    with pytest.raises(Http404):
        added(office, cash, "180", key=other.pk)
    with pytest.raises(Http404):
        priced(office, part, "180", key=other.pk)

    part.refresh_from_db()
    assert part.shop_price is None
    assert ShopPart.objects.get() == part
    assert amounts(cash) == ([5] if record is ShopPaymentFactory else [])


# Where it shows.


def test_shop_17_it_stands_alone_on_the_list_in_no_count_and_no_figure(office):
    workshop, branch = office.workshop, here(office)
    shop = ShopFactory(workshop=workshop, name="Kochi Spares")
    assert shops_for(workshop, branch, ShopKind.SPARE).cash_purchase is None

    cash = add_cash_purchase(workshop)
    ShopPartFactory(workshop=workshop, shop=shop, shop_price=Decimal("1000"))
    added(office, cash, "20")
    listed = shops_for(workshop, branch, ShopKind.SPARE)

    assert [row.shop for row in listed.turned_on] == [shop]
    assert listed.turned_off == []
    assert (listed.to_pay, listed.shops_to_pay) == (1000, 1)
    assert listed.cash_purchase.shop == cash
    assert (listed.cash_purchase.money.paid, listed.cash_purchase.money.balance) == (20, 0)


def test_shop_63_every_priced_part_there_reads_paid(office, cash):
    for price in ("500", "1000", "0", None):
        added(office, cash, price, ordered_on=ago(0 if price == "1000" else 2))
    first = ShopPart.objects.get(shop_price=500)
    priced(office, first, "600", reason="The paper says so")
    covered = money(office, cash).covered
    all_time = chosen_period(
        Period.ALL_TIME, ago(0), offered=SHOP_PERIODS, first_period=SHOP_FIRST_PERIOD
    )

    days = history_of(office.workshop, here(office), cash, HistoryAsk(all_time), covered).days

    marks = {str(row.part.shop_price): row.mark for day in days for row in day.rows}
    assert marks == {"600.00": "paid", "1000.00": "paid", "0.00": "free", "None": "not_priced"}


def test_shop_66_it_is_the_last_shop_to_choose(office, cash):
    for name in ("Star Spares", "anu Motors", "Delta Parts"):
        ShopFactory(workshop=office.workshop, name=name)

    assert [shop.name for shop in shops_to_choose(office.workshop)] == [
        "anu Motors",
        "Delta Parts",
        "Star Spares",
        "Cash purchase",
    ]
