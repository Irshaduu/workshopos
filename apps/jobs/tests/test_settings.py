"""The workshop's own settings for its job cards: first its spare parts markup (docs/rules/parts.md,
PART-32, PART-33, PART-37; docs/rules/change-history.md, CHANGE-18). The page's wiring is in
test_settings_pages.py."""

import threading
import uuid
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, transaction

from apps.accounts.tests.factories import MembershipFactory
from apps.audit.models import Change, ChangedRecord
from apps.audit.selectors import figures_after, figures_before
from apps.core.tests.postgresql import refused_by_postgresql, wait_for_a_lock
from apps.jobs.markup import price_with_markup
from apps.jobs.models import JobsSettings
from apps.jobs.settings_forms import MARKUP_WORDS, NOT_READ, SettingsForm
from apps.jobs.settings_selectors import jobs_settings, look_at_markup
from apps.jobs.settings_services import MarkupMoved, save_spare_markup
from apps.jobs.tests.factories import JobsSettingsFactory
from apps.workshops.models import Branch
from apps.workshops.tests.factories import BranchFactory, WorkshopFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def owner():
    return MembershipFactory(owner=True)


def save(owner, markup, *, opened=None, reason="", key=None, branch=None):
    """Saves the markup as the page Settings does, for a box that held `opened`."""
    save_spare_markup(
        owner.workshop,
        branch or Branch.objects.for_workshop(owner.workshop).first(),
        owner.user,
        key or uuid.uuid7(),
        opened=opened,
        markup=markup,
        reason=reason,
    )


def markup_of(owner):
    return jobs_settings(owner.workshop).spare_markup


def kept(owner):
    return list(Change.objects.for_workshop(owner.workshop).order_by("at"))


# What it makes of a shop price (PART-33).


@pytest.mark.parametrize(
    ("shop_price", "markup", "priced"),
    [
        pytest.param("3000", 40, "4200", id="the rule's own"),
        pytest.param("2967.75", 40, "4155", id="up to the next whole rupee"),
        pytest.param("10.01", 0, "11", id="up, never to the nearest"),
        pytest.param("700", 10, "770", id="exact, where a computer's own fractions make it 771"),
        pytest.param("1000", 0, "1000", id="0 sells a part at its cost"),
        pytest.param("1000", 999, "10990", id="the most"),
        pytest.param("9999999999.99", 0, "10000000000", id="the biggest price there is"),
    ],
)
def test_part_33_the_price_is_the_cost_with_the_markup_up_to_a_whole_rupee(
    shop_price, markup, priced
):
    assert price_with_markup(Decimal(shop_price), markup) == Decimal(priced)


# Each workshop's own (PART-32).


def test_part_32_every_workshop_starts_with_none_and_reading_writes_nothing(owner):
    settings = jobs_settings(owner.workshop)

    assert settings.spare_markup is None
    assert not JobsSettings.objects.for_workshop(owner.workshop).exists()


def test_part_32_each_workshop_has_its_own(owner):
    other = MembershipFactory(owner=True)
    save(other, 25)

    save(owner, 40)

    assert (markup_of(owner), markup_of(other)) == (40, 25)


@pytest.mark.parametrize("markup", [0, 999])
def test_part_32_a_0_and_the_most_are_numbers_like_any_other(owner, markup):
    save(owner, markup)

    assert markup_of(owner) == markup


def test_part_32_postgresql_keeps_it_a_percent_from_0_to_999_one_for_each_workshop():
    refused_by_postgresql(lambda: JobsSettingsFactory(spare_markup=1000), "markup_most")
    refused_by_postgresql(lambda: JobsSettingsFactory(spare_markup=-1), "spare_markup_check")
    workshop = WorkshopFactory()
    JobsSettingsFactory(workshop=workshop)
    refused_by_postgresql(lambda: JobsSettingsFactory(workshop=workshop), "one_each")


@pytest.mark.parametrize(
    ("typed", "markup"),
    [("40", 40), (" 40 ", 40), ("0", 0), ("007", 7), ("999", 999), ("40.0", 40), ("", None)],
)
def test_part_32_a_whole_percent_is_read_and_an_empty_box_is_none(typed, markup):
    form = SettingsForm({"spare_markup": typed}, saved=JobsSettings())

    assert form.is_valid(), form.errors
    assert form.cleaned_data["spare_markup"] == markup


@pytest.mark.parametrize(
    "typed", ["40%", "40.5", "-5", "1000", "1,000", "4_0", "1e2", "forty", "४०", "9" * 5000]
)
def test_part_32_anything_else_is_refused_never_guessed(typed):
    form = SettingsForm({"spare_markup": typed}, saved=JobsSettings())

    assert form.errors == {"spare_markup": [MARKUP_WORDS]}


# The first one, and a change (PART-37, CHANGE-7, CHANGE-18).


def test_part_37_typing_it_the_first_time_asks_no_why_and_keeps_no_change(owner):
    save(owner, 40)

    assert markup_of(owner) == 40
    assert kept(owner) == []


def test_part_37_a_change_is_kept_with_who_when_and_why(owner):
    save(owner, 40)
    key = uuid.uuid7()

    save(owner, 35, opened=40, reason="  Customers  compare prices ", key=key)

    assert markup_of(owner) == 35
    (change,) = kept(owner)
    assert (change.pk, change.what, change.label) == (
        key,
        ChangedRecord.SETTING,
        "Spare parts markup",
    )
    assert change.record_key == jobs_settings(owner.workshop).pk
    assert figures_before(change) == {"spare_markup": 40}
    assert figures_after(change) == {"spare_markup": 35}
    assert (change.by, change.reason) == (owner.user, "Customers compare prices")
    assert not change.deleted


@pytest.mark.parametrize("reason", ["", "   "])
def test_part_37_a_change_with_no_why_is_refused_and_changes_nothing(owner, reason):
    save(owner, 40)

    with pytest.raises(ValidationError) as refused:
        save(owner, 35, opened=40, reason=reason)

    assert refused.value.message_dict == {"reason": ["Type why it changes."]}
    assert markup_of(owner) == 40
    assert kept(owner) == []


def test_part_37_emptying_it_is_a_change_and_so_is_typing_it_again(owner):
    """So the history has no hole in it: 40, then none, then 30."""
    save(owner, 40)
    save(owner, None, opened=40, reason="We sell at MRP now")

    with pytest.raises(ValidationError):
        save(owner, 30, opened=None)
    save(owner, 30, opened=None, reason="Back to a markup")

    assert markup_of(owner) == 30
    assert [(figures_before(c), figures_after(c)) for c in kept(owner)] == [
        ({"spare_markup": 40}, {"spare_markup": None}),
        ({"spare_markup": None}, {"spare_markup": 30}),
    ]


def test_change_18_a_change_is_kept_in_the_branch_its_page_was_open_in(owner):
    save(owner, 40)
    second = BranchFactory(workshop=owner.workshop)

    save(owner, 35, opened=40, reason="Lower", branch=second)

    (change,) = kept(owner)
    assert change.branch == second


def test_part_37_the_same_send_twice_keeps_one_change(owner):
    save(owner, 40)
    key = uuid.uuid7()

    for _ in range(2):
        save(owner, 35, opened=40, reason="Lower", key=key)

    assert markup_of(owner) == 35
    assert len(kept(owner)) == 1


def test_part_37_the_same_number_from_two_owners_is_no_second_change(owner):
    save(owner, 40)
    save(owner, 35, opened=40, reason="Lower")

    save(owner, 35, opened=40, reason="Lower, as we said")

    assert [change.reason for change in kept(owner)] == ["Lower"]


@pytest.mark.parametrize("now", [35, None])
def test_part_37_a_number_that_someone_else_changed_meanwhile_is_never_written_over(owner, now):
    save(owner, 40)
    save(owner, now, opened=40, reason="Changed first")

    with pytest.raises(MarkupMoved) as moved:
        save(owner, 45, opened=40, reason="Changed second")

    assert moved.value.now == now
    assert markup_of(owner) == now
    assert len(kept(owner)) == 1


def test_part_37_a_first_number_typed_over_one_that_came_meanwhile_is_refused(owner):
    save(owner, 40)

    with pytest.raises(MarkupMoved):
        save(owner, 30, opened=None)

    assert markup_of(owner) == 40


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("there_is_one", [True, False])
def test_part_37_of_two_saves_at_one_moment_the_second_finds_what_the_first_made(there_is_one):
    """It waits for the first one, also when there was no row yet to wait at."""
    owner = MembershipFactory(owner=True)
    opened = None
    if there_is_one:
        save(owner, 40)
        opened = 40
    found = []

    def send():
        try:
            save(owner, 45, opened=opened, reason="Second")
            found.append("saved")
        except MarkupMoved as moved:
            found.append(moved.now)
        finally:
            connection.close()

    second = threading.Thread(target=send)
    with transaction.atomic():
        save(owner, 35, opened=opened, reason="First")
        second.start()
        wait_for_a_lock()
    second.join()

    assert found == [35]
    assert markup_of(owner) == 35


# What the line under the box says, and when why is asked (PART-32, PART-37).


def test_part_32_the_line_says_what_a_part_of_1000_is_priced(owner):
    look = look_at_markup(jobs_settings(owner.workshop), 40)

    assert (look.markup, look.example, look.priced) == (40, Decimal("1000"), Decimal("1400"))
    assert look_at_markup(jobs_settings(owner.workshop), None).priced is None


def test_part_37_why_is_asked_of_every_number_but_the_first_and_the_saved_one(owner):
    first = look_at_markup(jobs_settings(owner.workshop), 40)
    save(owner, 40)
    settings = jobs_settings(owner.workshop)

    assert first.asks_why is False
    assert [look_at_markup(settings, typed).asks_why for typed in (40, 35, 0, None)] == [
        False,
        True,
        True,
        True,
    ]


def test_part_37_why_is_asked_when_it_is_typed_again_after_it_was_emptied(owner):
    save(owner, 40)
    save(owner, None, opened=40, reason="We sell at MRP now")
    settings = jobs_settings(owner.workshop)

    assert look_at_markup(settings, 30).asks_why is True
    assert look_at_markup(settings, None).asks_why is False


# What the box held as the page opened (PART-37).


@pytest.mark.parametrize(
    ("sent", "opened"),
    [
        pytest.param({"initial-spare_markup": "40"}, 40, id="a number"),
        pytest.param({"initial-spare_markup": ""}, None, id="an empty box"),
        pytest.param({}, None, id="a send that does not say"),
        pytest.param({"initial-spare_markup": "forty"}, NOT_READ, id="what nobody can read"),
    ],
)
def test_part_37_what_the_box_opened_with_is_read_from_its_hidden_value(sent, opened):
    form = SettingsForm({"spare_markup": "35", **sent}, saved=JobsSettings())

    assert form.opened() == opened


def test_part_37_an_opening_value_that_cannot_be_read_is_never_the_number_of_now(owner):
    for now in (None, 0, 40):
        JobsSettings.objects.for_workshop(owner.workshop).delete()
        JobsSettingsFactory(workshop=owner.workshop, spare_markup=now)

        with pytest.raises(MarkupMoved):
            save(owner, 35, opened=NOT_READ, reason="Lower")
