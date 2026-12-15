"""What adds, changes and deletes a shop part (apps/suppliers/services.py, docs/rules/shops.md)."""

import threading
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.http import Http404
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory
from apps.audit.models import Change, ChangedRecord
from apps.suppliers.models import Shop, ShopPart
from apps.suppliers.services import (
    PartChanged,
    ShopTurnedOff,
    StillToPay,
    add_part,
    change_part,
    delete_part,
    turn_off,
    turn_on,
)
from apps.suppliers.tests.factories import ShopFactory, ShopPartFactory, card_as
from apps.workshops.models import Branch
from apps.workshops.services import KeyUsed
from apps.workshops.tests.factories import BranchFactory


@pytest.fixture
def office(db):
    return MembershipFactory(role=Role.OFFICE)


@pytest.fixture
def shop(office):
    return ShopFactory(workshop=office.workshop, name="Bosch Kochi")


def here(member):
    return Branch.objects.for_workshop(member.workshop).first()


def added(member, shop, key=None, **typed):
    right = {"name": "Wiper blades", "quantity": Decimal("1"), "ordered_on": timezone.localdate()}
    return add_part(
        member.workshop, here(member), key or uuid.uuid7(), member.user, shop=shop, **right | typed
    )


def a_part(member, shop, **values):
    return ShopPartFactory(workshop=member.workshop, shop=shop, **values)


def changed(member, part, change_key=None, *, opened=None, reason="", **changes):
    """Changes a part from a card that opened with what `part` holds, or with what it is told."""
    opened = card_as(part) | (opened or {})
    return change_part(
        member.workshop,
        here(member),
        part.pk,
        change_key or uuid.uuid7(),
        member.user,
        typed=opened | changes,
        opened=opened,
        reason=reason,
    )


def deleted(member, part, change_key=None, reason="Given back to the shop"):
    return delete_part(
        member.workshop,
        here(member),
        part.pk,
        change_key or uuid.uuid7(),
        member.user,
        reason=reason,
    )


def figures(change):
    """A kept change's figures, shorter to read: name, before, after."""
    return [(figure["figure"], figure["before"], figure["after"]) for figure in change.figures]


# Adding.


def test_shop_18_and_20_a_part_is_added_to_its_shop_in_this_branch(office, shop):
    day = timezone.localdate() - timedelta(days=3)
    key = uuid.uuid7()

    part = added(
        office,
        shop,
        key,
        name="  Wiper  blades ",
        quantity=Decimal("2"),
        shop_price=Decimal("850"),
        ordered_on=day,
        received_on=day,
        ordered_for="BMW X5 KL07AB1234",
    )

    part.refresh_from_db()
    assert (part.pk, part.shop, part.workshop, part.branch) == (
        key,
        shop,
        office.workshop,
        here(office),
    )
    assert (part.name, part.ordered_for) == ("Wiper blades", "BMW X5 KL07AB1234")
    assert (part.quantity, part.shop_price, part.amount) == (2, 850, 1700)
    assert (part.ordered_on, part.received_on) == (day, day)
    assert part.typed_by == office.user


def test_shop_22_and_32_a_part_with_no_price_is_added_not_priced(office, shop):
    assert added(office, shop).shop_price is None


def test_change_7_adding_a_part_is_no_change(office, shop):
    added(office, shop, shop_price=Decimal("850"))

    assert not Change.objects.exists()


def test_shop_33_a_part_sent_twice_is_added_once_and_gets_the_one_saved_first(office, shop):
    key = uuid.uuid7()
    first = added(office, shop, key)

    assert added(office, shop, key, name=" Wiper  blades ") == first
    assert ShopPart.objects.get() == first


@pytest.mark.parametrize(
    "other",
    [
        {"name": "Horn"},
        {"quantity": Decimal("4")},
        {"shop_price": Decimal("850")},
        {"received_on": timezone.localdate()},
        {"ordered_for": "BMW X5"},
    ],
)
def test_shop_33_a_used_key_with_something_else_is_never_answered_as_added(office, shop, other):
    # As two sends of one form at one moment, which the page's own question first cannot tell.
    key = uuid.uuid7()
    first = added(office, shop, key)

    with pytest.raises(KeyUsed):
        added(office, shop, key, **other)

    assert ShopPart.objects.get() == first


def test_shop_33_the_key_of_a_part_deleted_since_never_adds_another(office, shop):
    key = uuid.uuid7()
    deleted(office, added(office, shop, key))

    with pytest.raises(KeyUsed):
        added(office, shop, key)

    assert not ShopPart.objects.exists()


def test_shop_14_a_turned_off_shop_takes_no_part(office, shop):
    turn_off(office.workshop, shop.pk)

    with pytest.raises(ShopTurnedOff) as refused:
        added(office, shop)

    assert refused.value.shop == shop
    assert not ShopPart.objects.exists()


def test_shop_33_a_repeat_after_the_shop_was_turned_off_still_gets_the_part_saved_first(
    office, shop
):
    key = uuid.uuid7()
    first = added(office, shop, key)
    turn_off(office.workshop, shop.pk)

    assert added(office, shop, key) == first


def test_a_part_is_checked_by_every_rule_before_it_is_saved(office, shop):
    with pytest.raises(ValidationError) as refused:
        added(office, shop, name="", quantity=Decimal("0"))

    assert {"name", "quantity"} <= refused.value.message_dict.keys()
    assert not ShopPart.objects.exists()


def test_shop_3_a_shop_or_a_key_of_another_workshop_is_not_found(office, shop):
    theirs = ShopPartFactory()

    with pytest.raises(Http404):
        added(office, theirs.shop)
    with pytest.raises(Http404):
        added(office, shop, theirs.pk)
    assert ShopPart.objects.get() == theirs


def test_shop_33_a_key_saved_for_another_shops_part_is_not_found(office, shop):
    key = uuid.uuid7()
    added(office, shop, key)

    with pytest.raises(Http404):
        added(office, ShopFactory(workshop=office.workshop), key)


# Changing.


def test_shop_29_every_box_of_a_part_can_change_but_its_shop(office, shop):
    part = a_part(office, shop, shop_price=None)
    day = timezone.localdate() - timedelta(days=2)

    saved = changed(
        office,
        part,
        name="Wiper blades, front",
        quantity=Decimal("2"),
        shop_price=Decimal("700"),
        ordered_on=day,
        received_on=None,
        ordered_for="Audi Q7",
    )

    saved.refresh_from_db()
    assert saved.pk == part.pk
    assert (saved.name, saved.ordered_for) == ("Wiper blades, front", "Audi Q7")
    assert (saved.quantity, saved.shop_price, saved.amount) == (2, 700, 1400)
    assert (saved.ordered_on, saved.received_on) == (day, None)
    assert saved.shop == shop


def test_change_7_a_first_price_needs_no_reason_and_keeps_nothing(office, shop):
    part = a_part(office, shop, shop_price=None)

    changed(office, part, shop_price=Decimal("850"))

    part.refresh_from_db()
    assert part.shop_price == 850
    assert not Change.objects.exists()


@pytest.mark.parametrize(
    ("changes", "kept"),
    [
        pytest.param(
            {"shop_price": Decimal("4700")},
            [("shop_price", "4200.00", "4700.00"), ("amount", "8400.00", "9400.00")],
            id="a new price",
        ),
        pytest.param(
            {"quantity": Decimal("3")}, [("amount", "8400.00", "12600.00")], id="a new quantity"
        ),
        pytest.param(
            {"shop_price": None},
            [("shop_price", "4200.00", None), ("amount", "8400.00", None)],
            id="a price emptied",
        ),
        pytest.param(
            {"shop_price": Decimal("0")},
            [("shop_price", "4200.00", "0.00"), ("amount", "8400.00", "0.00")],
            id="made free",
        ),
    ],
)
def test_shop_30_a_change_that_moves_a_priced_parts_amount_is_kept_with_why(
    office, shop, changes, kept
):
    part = a_part(office, shop, name="Shock absorber", quantity=2, shop_price=Decimal("4200"))
    key = uuid.uuid7()

    changed(office, part, key, reason=" The shop's  bill says so ", **changes)

    change = Change.objects.get()
    assert figures(change) == kept
    assert (change.pk, change.what, change.record_key) == (key, ChangedRecord.SHOP_PART, part.pk)
    assert change.label == "Shock absorber, Bosch Kochi"
    assert (change.reason, change.by, change.deleted) == (
        "The shop's bill says so",
        office.user,
        False,
    )
    assert change.branch == part.branch


def test_shop_30_a_free_part_given_a_price_is_a_change_because_0_is_a_price(office, shop):
    part = a_part(office, shop, shop_price=Decimal("0"))

    with pytest.raises(ValidationError):
        changed(office, part, shop_price=Decimal("500"))


@pytest.mark.parametrize("reason", ["", "   "])
def test_shop_30_a_new_amount_with_no_reason_is_refused_and_saves_nothing(office, shop, reason):
    part = a_part(office, shop, shop_price=Decimal("4200"))

    with pytest.raises(ValidationError) as refused:
        changed(office, part, reason=reason, shop_price=Decimal("4700"), name="Typed too")

    assert refused.value.message_dict == {"reason": ["Type why the amount changes."]}
    part.refresh_from_db()
    assert part.shop_price == 4200
    assert part.name != "Typed too"
    assert not Change.objects.exists()


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"name": "Wiper blades, front pair"}, id="its name"),
        pytest.param({"ordered_for": "Audi Q7"}, id="what it was ordered for"),
        pytest.param({"received_on": None}, id="its day"),
        pytest.param(
            {"quantity": Decimal("1"), "shop_price": Decimal("2000")},
            id="one at 2,000 in place of two at 1,000",
        ),
    ],
)
def test_shop_30_a_change_that_leaves_the_amount_needs_no_reason_and_keeps_nothing(
    office, shop, changes
):
    part = a_part(office, shop, quantity=2, shop_price=Decimal("1000"))

    saved = changed(office, part, **changes)

    saved.refresh_from_db()
    assert {box: getattr(saved, box) for box in changes} == changes
    assert saved.amount == 2000
    assert not Change.objects.exists()


def test_change_19_office_changes_and_deletes_a_part_at_any_time(office, shop):
    # A part is a purchase, so the edit window of a payment never holds it.
    long_ago = timezone.now() - timedelta(days=400)
    part = a_part(office, shop, typed_at=long_ago, ordered_on=long_ago.date(), received_on=None)

    changed(office, part, reason="The shop's bill came", shop_price=Decimal("1200"))
    part.refresh_from_db()
    deleted(office, part)

    assert Change.objects.count() == 2


def test_shop_33_one_change_sent_twice_is_kept_once(office, shop):
    part = a_part(office, shop, shop_price=Decimal("4200"))
    key = uuid.uuid7()
    opened = {"quantity": part.quantity, "shop_price": part.shop_price}
    send = {"opened": opened, "reason": "Typed wrong", "shop_price": Decimal("4700")}

    changed(office, part, key, **send)
    changed(office, part, key, **send)

    assert Change.objects.count() == 1
    part.refresh_from_db()
    assert part.shop_price == 4700


def test_shop_33_another_price_under_a_key_already_kept_is_refused_never_lost(office, shop):
    """The card opened again after its save, as Back does with no script, holds the same key. Its
    new price was once dropped, and the page said it was saved."""
    part = a_part(office, shop, shop_price=Decimal("4200"))
    key = uuid.uuid7()
    changed(office, part, key, shop_price=Decimal("4700"), reason="Typed wrong")
    part.refresh_from_db()

    with pytest.raises(PartChanged) as refused:
        changed(office, part, key, shop_price=Decimal("4800"), reason="Read it again")

    assert refused.value.part.shop_price == 4700
    assert Change.objects.count() == 1


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        pytest.param({"shop_price": Decimal("4700")}, "Read it again", id="another reason"),
        pytest.param({"name": "Horn, left"}, "Typed wrong", id="the price put back"),
        pytest.param({}, "Typed wrong", id="all put back"),
    ],
)
def test_shop_33_a_saved_card_sent_again_with_something_else_is_refused_never_answered_as_saved(
    office, shop, changes, reason
):
    part = a_part(office, shop, shop_price=Decimal("4200"), name="Horn")
    key = uuid.uuid7()
    opened = {"quantity": part.quantity, "shop_price": part.shop_price}
    first = {"shop_price": Decimal("4700"), "name": "Horn, left"}
    changed(office, part, key, opened=opened, reason="Typed wrong", **first)

    with pytest.raises(PartChanged):
        changed(office, part, key, opened=opened, reason=reason, **changes)

    assert Change.objects.get().reason == "Typed wrong"
    part.refresh_from_db()
    assert (part.shop_price, part.name) == (4700, "Horn, left")


def test_shop_33_a_first_price_sent_twice_is_saved_once_and_gets_the_same_answer(office, shop):
    # Nothing is kept for a first price, so its repeat is known by what it says.
    part = a_part(office, shop, shop_price=None)
    send = {
        "opened": {"quantity": part.quantity, "shop_price": None},
        "shop_price": Decimal("850"),
    }

    changed(office, part, **send)

    assert changed(office, part, **send).shop_price == 850


def test_shop_82_a_change_saves_only_what_its_person_changed_over_the_part_as_it_is_now(
    office, shop
):
    part = a_part(office, shop, name="Wiper", shop_price=None)
    opened = {"quantity": part.quantity, "shop_price": None}

    # Both opened the card. One typed the price, then the other put the name right.
    changed(office, part, opened=opened, shop_price=Decimal("850"))
    changed(office, part, opened=opened, name="Wiper blades")

    part.refresh_from_db()
    assert (part.name, part.shop_price) == ("Wiper blades", 850)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        pytest.param({"shop_price": Decimal("900")}, {"shop_price": Decimal("950")}, id="a price"),
        pytest.param({"quantity": Decimal("2")}, {"shop_price": Decimal("950")}, id="the other"),
        pytest.param({"shop_price": None}, {"quantity": Decimal("3")}, id="a price emptied"),
    ],
)
def test_shop_82_money_someone_else_changed_meanwhile_is_refused_whole(office, shop, first, second):
    part = a_part(office, shop, name="Wiper", shop_price=Decimal("850"))
    opened = {"quantity": part.quantity, "shop_price": part.shop_price}
    changed(office, part, opened=opened, reason="First", **first)

    with pytest.raises(PartChanged) as refused:
        changed(office, part, opened=opened, reason="Second", name="Typed too", **second)

    part.refresh_from_db()
    assert refused.value.part == part
    assert part.name == "Wiper"
    assert Change.objects.get().reason == "First"


def test_shop_82_a_send_that_does_not_say_what_its_card_opened_with_changes_no_money(office, shop):
    part = a_part(office, shop, shop_price=Decimal("850"))

    with pytest.raises(PartChanged):
        changed(office, part, opened={"quantity": None}, reason="Sent by hand", shop_price=None)


def test_shop_12_a_part_of_a_turned_off_shop_changes_nothing(office, shop):
    part = a_part(office, shop, name="Wiper", shop_price=None)
    turn_off(office.workshop, shop.pk)

    with pytest.raises(ShopTurnedOff):
        changed(office, part, name="Changed")
    with pytest.raises(ShopTurnedOff):
        deleted(office, part)

    part.refresh_from_db()
    assert part.name == "Wiper"


def test_a_change_checks_every_rule_before_it_saves(office, shop):
    part = a_part(office, shop)

    with pytest.raises(ValidationError) as refused:
        changed(office, part, received_on=part.ordered_on - timedelta(days=1))

    assert list(refused.value.message_dict) == ["received_on"]


def test_shop_33_a_change_key_kept_for_another_part_is_not_found(office, shop):
    key = uuid.uuid7()
    one, other = (a_part(office, shop) for _ in range(2))
    changed(office, one, key, reason="First", shop_price=Decimal("1"))

    with pytest.raises(Http404):
        changed(office, other, key, reason="Second", shop_price=Decimal("2"))

    other.refresh_from_db()
    assert other.shop_price == 1000


# Deleting.


def test_shop_31_a_deleted_part_is_gone_and_kept_in_the_change_history(office, shop):
    day = timezone.localdate() - timedelta(days=6)
    part = a_part(
        office, shop, name="Horn", quantity=2, shop_price=350, ordered_on=day, received_on=day
    )
    part_key, key = part.pk, uuid.uuid7()

    kept = deleted(office, part, key, reason=" Given  back ")

    assert not ShopPart.objects.exists()
    assert kept == Change.objects.get()
    assert (kept.pk, kept.record_key, kept.label) == (key, part_key, "Horn, Bosch Kochi")
    assert (kept.deleted, kept.reason, kept.by) == (True, "Given back", office.user)
    assert figures(kept) == [("ordered_on", day.isoformat(), None), ("amount", "700.00", None)]


def test_shop_31_a_delete_keeps_the_amount_as_it_is_then_not_as_its_question_said(office, shop):
    part = a_part(office, shop, quantity=2, shop_price=Decimal("4200"))
    changed(office, part, shop_price=Decimal("4700"), reason="Typed wrong")

    kept = delete_part(
        office.workshop, here(office), part.pk, uuid.uuid7(), office.user, reason="Given back"
    )

    assert {figure["figure"]: figure["before"] for figure in kept.figures}["amount"] == "9400.00"


def test_shop_31_a_part_not_priced_is_kept_with_its_day_and_no_amount(office, shop):
    part = a_part(office, shop, shop_price=None)

    kept = deleted(office, part)

    assert figures(kept) == [("ordered_on", part.ordered_on.isoformat(), None)]


@pytest.mark.parametrize("reason", ["", "   "])
def test_shop_31_a_delete_says_why(office, shop, reason):
    part = a_part(office, shop)

    with pytest.raises(ValidationError) as refused:
        deleted(office, part, reason=reason)

    assert refused.value.message_dict == {"reason": ["Type why this part is deleted."]}
    assert ShopPart.objects.get() == part
    assert not Change.objects.exists()


def test_shop_33_a_delete_sent_twice_is_kept_once_and_gets_the_same_answer(office, shop):
    part = a_part(office, shop)
    key = uuid.uuid7()
    first = deleted(office, part, key)

    assert deleted(office, part, key) == first
    assert Change.objects.count() == 1


def test_shop_82_a_part_deleted_already_is_not_found_by_another_delete_or_change(office, shop):
    part = a_part(office, shop)
    deleted(office, part)

    with pytest.raises(Http404):
        deleted(office, part)
    with pytest.raises(Http404):
        changed(office, part, name="Changed")
    assert Change.objects.count() == 1


def test_shop_33_a_change_kept_under_the_key_is_never_taken_for_a_delete(office, shop):
    part = a_part(office, shop)
    key = uuid.uuid7()
    changed(office, part, key, reason="Typed wrong", shop_price=Decimal("1"))
    deleted(office, part)

    with pytest.raises(Http404):
        deleted(office, part, key)


# Another branch's part, and the locks.

SAVES = [
    pytest.param(lambda member, part: changed(member, part, name="Changed"), id="change"),
    pytest.param(deleted, id="delete"),
]


@pytest.mark.parametrize("save", SAVES)
def test_shop_3_a_part_of_another_branch_or_workshop_is_not_found_and_stays(office, shop, save):
    there = BranchFactory(workshop=office.workshop)
    for part in (a_part(office, shop, name="Wiper", branch=there), ShopPartFactory(name="Wiper")):
        with pytest.raises(Http404):
            save(office, part)
        part.refresh_from_db()
        assert part.name == "Wiper"


@pytest.mark.parametrize(
    "save",
    [pytest.param(lambda member, part: added(member, part.shop), id="add"), *SAVES],
)
def test_shop_43_every_change_of_a_part_locks_its_shops_row_first(office, shop, save):
    part = a_part(office, shop)

    with CaptureQueriesContext(connection) as queries:
        save(office, part)

    locks = [query["sql"] for query in queries.captured_queries if "FOR UPDATE" in query["sql"]]
    assert 'FROM "suppliers_shop" ' in locks[0]


# Turn off asks what is to pay (SHOP-10).


def test_shop_10_a_shop_is_not_turned_off_while_anything_is_to_pay(office, shop):
    a_part(office, shop, quantity=2, shop_price=Decimal("11075"))

    with pytest.raises(StillToPay) as refused:
        turn_off(office.workshop, shop.pk)

    assert (refused.value.shop, refused.value.to_pay) == (shop, 22150)
    shop.refresh_from_db()
    assert shop.is_active


@pytest.mark.parametrize("price", [None, Decimal("0")])
def test_shop_10_a_shop_with_nothing_to_pay_is_turned_off(office, shop, price):
    a_part(office, shop, shop_price=price)

    assert turn_off(office.workshop, shop.pk).is_active is False


def test_shop_10_what_another_branch_has_to_pay_counts_too(office, shop):
    # Turning a shop off turns it off for every branch, so the other one could not pay it.
    there = BranchFactory(workshop=office.workshop)
    a_part(office, shop, branch=there, shop_price=Decimal("500"))

    with pytest.raises(StillToPay):
        turn_off(office.workshop, shop.pk)


def test_shop_11_turning_off_a_shop_that_is_off_already_is_never_refused(office, shop):
    # It cannot happen by the pages, and a repeat still ends the way it was tapped.
    a_part(office, shop)
    Shop.objects.filter(pk=shop.pk).update(is_active=False)

    assert turn_off(office.workshop, shop.pk).is_active is False
    assert turn_on(office.workshop, shop.pk).is_active is True


@pytest.mark.django_db(transaction=True)
def test_shop_43_a_part_added_while_its_shop_is_turned_off_is_refused_never_left_behind():
    """Both saves start at one moment, on their own connections, and each waits for the shop's
    row. Whichever comes first, the shop never ends turned off with something to pay."""
    member = MembershipFactory(role=Role.OFFICE)
    shop = ShopFactory(workshop=member.workshop)
    start = threading.Barrier(2)
    answers = {}

    def run(name, save):
        try:
            start.wait(timeout=10)
            answers[name] = save()
        except (ShopTurnedOff, StillToPay) as refused:
            answers[name] = refused
        finally:
            connection.close()

    threads = [
        threading.Thread(
            target=run, args=("add", lambda: added(member, shop, shop_price=Decimal("500")))
        ),
        threading.Thread(target=run, args=("off", lambda: turn_off(member.workshop, shop.pk))),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    shop.refresh_from_db()
    if shop.is_active:
        assert isinstance(answers["off"], StillToPay)
        assert ShopPart.objects.get() == answers["add"]
    else:
        assert isinstance(answers["add"], ShopTurnedOff)
        assert not ShopPart.objects.exists()
