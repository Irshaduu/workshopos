"""A branch's letterhead: what PostgreSQL holds it to, each save kept, and the version in force
at a moment (docs/rules/workshop-profile.md, docs/rules/printed-bill.md, ADR-0040).

Fake details only, like 90000 00001.
"""

import datetime
import uuid

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.workshops.logo import KeptLogo
from apps.workshops.models import (
    LOGO_MAX_BYTES,
    Branch,
    Letterhead,
    LogoKind,
    address_problem,
    phone_problem,
    tidy_address,
)
from apps.workshops.selectors import letterhead_at, logo_of, saved_letterhead
from apps.workshops.services import KeyUsed, save_letterhead
from apps.workshops.tests.factories import BranchFactory, LetterheadFactory, WorkshopFactory

A_LOGO = KeptLogo(b"\x89PNG one", LogoKind.PNG, 800, 182)
ANOTHER_LOGO = KeptLogo(b"\xff\xd8 two", LogoKind.JPEG, 400, 400)


@pytest.fixture
def workshop(db):
    return WorkshopFactory()


@pytest.fixture
def branch(workshop):
    return Branch.objects.for_workshop(workshop).get()


def refused_by_postgresql(**boxes):
    """Whether PostgreSQL refuses a version with these boxes, saved with no check of Django's."""
    version = LetterheadFactory.build(workshop=WorkshopFactory(), **boxes)
    try:
        with transaction.atomic():
            version.save(force_insert=True)
    except IntegrityError:
        return True
    return False


# ---------- What PostgreSQL holds a letterhead to (PROFILE-3 to PROFILE-7, PROFILE-11) ----------


@pytest.mark.django_db
def test_profile_11_a_logo_is_whole_or_not_there_at_all():
    assert refused_by_postgresql(logo=b"\x89PNG", logo_kind="", logo_width=800, logo_height=182)
    assert refused_by_postgresql(logo=None, logo_kind="png", logo_width=None, logo_height=None)
    assert refused_by_postgresql(logo=b"\x89PNG", logo_kind="png", logo_width=0, logo_height=182)
    assert not refused_by_postgresql(
        logo=b"\x89PNG", logo_kind="png", logo_width=800, logo_height=182
    )


@pytest.mark.django_db
def test_profile_8_a_logo_is_only_a_png_or_a_jpeg():
    assert refused_by_postgresql(logo=b"GIF89a", logo_kind="gif", logo_width=8, logo_height=8)


@pytest.mark.django_db
def test_profile_11_a_kept_logo_is_never_bigger_than_the_guard():
    big = b"\0" * (LOGO_MAX_BYTES + 1)

    assert refused_by_postgresql(logo=big, logo_kind="png", logo_width=800, logo_height=400)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "address",
    [
        "One\nTwo\nThree\nFour",
        "x" * 51,
        "One\n\nThree",
        "\nOne",
        "One\n",
    ],
)
def test_profile_3_postgresql_holds_the_address_to_three_lines_of_fifty(address):
    assert refused_by_postgresql(address=address)


@pytest.mark.django_db
@pytest.mark.parametrize("address", ["", "x" * 50, "One\nTwo\nThree"])
def test_profile_3_an_address_of_up_to_three_lines_of_fifty_is_kept(address):
    assert not refused_by_postgresql(address=address)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "phone",
    ["12345", "+91 900000000000001", "90000+00001", "phone 9000000001", "+"],
)
def test_profile_5_postgresql_refuses_a_phone_of_another_shape(phone):
    assert refused_by_postgresql(phone=phone)
    assert refused_by_postgresql(contact_phone=phone)


@pytest.mark.django_db
@pytest.mark.parametrize("phone", ["+91 90000 00001", "0400 0000001", "(0400) 000-0001", ""])
def test_profile_5_a_phone_is_kept_with_the_owners_own_spacing(phone):
    assert not refused_by_postgresql(phone=phone, contact_phone=phone, contact_name="")


@pytest.mark.django_db
def test_profile_7_a_contacts_name_needs_the_contacts_phone():
    assert refused_by_postgresql(contact_name="Anil KP", contact_phone="")
    assert not refused_by_postgresql(contact_name="", contact_phone="+91 90000 00002")


# ---------- Tidied and checked before saving (PROFILE-4, PROFILE-5, PROFILE-7) ----------


def test_profile_4_the_address_is_tidied_line_by_line():
    typed = "  1  Example Road,  Sample Nagar \r\n\r\n   \nMalappuram,   Kerala 676000  \n"

    assert tidy_address(typed) == "1 Example Road, Sample Nagar\nMalappuram, Kerala 676000"


def test_profile_3_an_address_problem_is_said_in_words():
    assert address_problem("One\nTwo\nThree") == ""
    assert "at most 3 lines, and this one has 4" in address_problem("A\nB\nC\nD")
    assert "at most 50 characters, and one has 51" in address_problem("x" * 51)


def test_profile_5_a_phone_problem_is_said_in_words():
    assert phone_problem("") == ""
    assert phone_problem("+91 90000 00001") == ""
    assert phone_problem("12345") == "A phone is 7 to 15 digits, like +91 90000 00001."


@pytest.mark.django_db
def test_profile_7_a_save_tidies_the_boxes_and_asks_for_a_contacts_phone(workshop, branch):
    version = Letterhead(
        workshop=workshop,
        branch=branch,
        phone="  +91  90000 00001 ",
        email=" office@example.com ",
        contact_name="anil kp",
    )

    with pytest.raises(ValidationError) as refused:
        version.clean()

    assert version.phone == "+91 90000 00001"
    assert version.email == "office@example.com"
    assert version.contact_name == "Anil Kp"
    assert refused.value.message_dict == {
        "contact_phone": ["Type the contact's phone too, or leave the name empty."]
    }


# ---------- Each save kept (PROFILE-12 to PROFILE-15) ----------


def all_versions(workshop, branch):
    return list(
        Letterhead.objects.for_workshop(workshop).for_branch(branch).order_by("saved_at", "id")
    )


def test_profile_13_a_save_keeps_a_new_version(workshop, branch):
    saved = save_letterhead(
        workshop, branch, uuid.uuid7(), changes={"phone": "+91 90000 00001"}, logo=A_LOGO
    )

    assert all_versions(workshop, branch) == [saved]
    assert saved.phone == "+91 90000 00001"
    assert bytes(saved.logo) == A_LOGO.data
    assert (saved.logo_kind, saved.logo_width, saved.logo_height) == ("png", 800, 182)


def test_profile_13_an_old_version_never_changes(workshop, branch):
    first = save_letterhead(workshop, branch, uuid.uuid7(), changes={"phone": "+91 90000 00001"})

    save_letterhead(workshop, branch, uuid.uuid7(), changes={"phone": "+91 90000 00009"})

    first.refresh_from_db()
    assert first.phone == "+91 90000 00001"
    assert len(all_versions(workshop, branch)) == 2


def test_profile_14_a_save_puts_only_its_changes_over_the_newest_version(workshop, branch):
    save_letterhead(
        workshop,
        branch,
        uuid.uuid7(),
        changes={"address": "1 Example Road", "phone": "+91 90000 00001"},
        logo=A_LOGO,
    )
    # One owner opened the page then; another saves a new phone before the first one saves.
    save_letterhead(workshop, branch, uuid.uuid7(), changes={"phone": "+91 90000 00009"})

    newest = save_letterhead(workshop, branch, uuid.uuid7(), changes={"email": "a@example.com"})

    assert (newest.address, newest.phone, newest.email) == (
        "1 Example Road",
        "+91 90000 00009",
        "a@example.com",
    )
    assert bytes(newest.logo) == A_LOGO.data


def test_profile_14_a_save_that_changed_nothing_keeps_no_version(workshop, branch):
    save_letterhead(workshop, branch, uuid.uuid7(), changes={"phone": "+91 90000 00001"})

    assert save_letterhead(workshop, branch, uuid.uuid7(), changes={}) is None
    assert (
        save_letterhead(workshop, branch, uuid.uuid7(), changes={"phone": " +91  90000 00001 "})
        is None
    )
    assert len(all_versions(workshop, branch)) == 1


def test_profile_14_a_first_save_with_nothing_in_it_keeps_no_version(workshop, branch):
    assert save_letterhead(workshop, branch, uuid.uuid7(), changes={"phone": ""}) is None
    assert all_versions(workshop, branch) == []


def test_profile_15_a_save_sent_twice_is_kept_once(workshop, branch):
    key = uuid.uuid7()

    first = save_letterhead(workshop, branch, key, changes={"phone": "+91 90000 00001"})
    again = save_letterhead(workshop, branch, key, changes={"phone": "+91 90000 00001"})

    assert again == first
    assert len(all_versions(workshop, branch)) == 1


def test_profile_15_a_logo_sent_twice_is_kept_once(workshop, branch):
    key = uuid.uuid7()

    first = save_letterhead(workshop, branch, key, changes={}, logo=A_LOGO)
    again = save_letterhead(workshop, branch, key, changes={}, logo=A_LOGO)

    assert again == first
    assert len(all_versions(workshop, branch)) == 1


def test_profile_15_a_repeat_after_another_owners_save_still_gets_the_version_saved_first(
    workshop, branch
):
    key = uuid.uuid7()
    first = save_letterhead(workshop, branch, key, changes={"phone": "+91 90000 00001"})
    save_letterhead(workshop, branch, uuid.uuid7(), changes={"phone": "+91 90000 00009"})

    again = save_letterhead(workshop, branch, key, changes={"phone": "+91 90000 00001"})

    assert again == first
    assert all_versions(workshop, branch)[-1].phone == "+91 90000 00009"


@pytest.mark.parametrize(
    "sent",
    [
        pytest.param({"changes": {"phone": "+91 90000 00009"}}, id="another phone"),
        pytest.param({"changes": {"email": "a@example.com"}}, id="another box"),
        pytest.param({"changes": {}, "logo": ANOTHER_LOGO}, id="another logo"),
        pytest.param({"changes": {}, "remove_logo": True}, id="the logo removed"),
        # A box typed back to what the page opened with is in no `changes`.
        pytest.param({"changes": {}, "logo": A_LOGO}, id="the phone put back"),
        pytest.param({"changes": {"phone": "+91 90000 00001"}}, id="no logo chosen"),
    ],
)
def test_profile_15_an_old_page_with_something_else_in_it_is_refused_never_lost(
    workshop, branch, sent
):
    key = uuid.uuid7()
    saved = save_letterhead(
        workshop, branch, key, changes={"phone": "+91 90000 00001"}, logo=A_LOGO
    )

    with pytest.raises(KeyUsed):
        save_letterhead(workshop, branch, key, **sent)

    assert all_versions(workshop, branch) == [saved]


def test_profile_15_an_old_page_with_every_box_put_back_is_refused_too(workshop, branch):
    save_letterhead(workshop, branch, uuid.uuid7(), changes={"phone": "+91 90000 00001"})
    key = uuid.uuid7()
    save_letterhead(workshop, branch, key, changes={"phone": "+91 90000 00009"})

    with pytest.raises(KeyUsed):
        save_letterhead(workshop, branch, key, changes={})

    assert all_versions(workshop, branch)[-1].phone == "+91 90000 00009"


def test_profile_15_an_old_page_that_could_not_even_print_now_is_refused_the_same_way(
    workshop, branch
):
    # The name was saved from this page, so both its boxes emptied leave a name with no phone.
    save_letterhead(workshop, branch, uuid.uuid7(), changes={"contact_phone": "+91 90000 00001"})
    key = uuid.uuid7()
    save_letterhead(workshop, branch, key, changes={"contact_name": "Ravi"})

    with pytest.raises(KeyUsed):
        save_letterhead(
            workshop, branch, key, changes={"contact_name": "Ravi", "contact_phone": ""}
        )


def test_profile_12_a_new_logo_takes_the_old_ones_place(workshop, branch):
    save_letterhead(workshop, branch, uuid.uuid7(), changes={}, logo=A_LOGO)

    newest = save_letterhead(workshop, branch, uuid.uuid7(), changes={}, logo=ANOTHER_LOGO)

    assert bytes(newest.logo) == ANOTHER_LOGO.data
    assert (newest.logo_kind, newest.logo_width, newest.logo_height) == ("jpeg", 400, 400)


def test_profile_12_remove_the_logo_takes_it_away(workshop, branch):
    save_letterhead(
        workshop, branch, uuid.uuid7(), changes={"phone": "+91 90000 00001"}, logo=A_LOGO
    )

    newest = save_letterhead(workshop, branch, uuid.uuid7(), changes={}, remove_logo=True)

    assert newest.logo is None
    assert (newest.logo_kind, newest.logo_width, newest.logo_height) == ("", None, None)
    assert newest.phone == "+91 90000 00001"


def test_profile_2_a_save_never_touches_another_branchs_letterhead(workshop, branch):
    other = BranchFactory(workshop=workshop)
    theirs = LetterheadFactory(workshop=workshop, branch=other)

    save_letterhead(workshop, branch, uuid.uuid7(), changes={"phone": "+91 90000 00009"})

    assert all_versions(workshop, other) == [theirs]
    assert all_versions(workshop, branch)[0].address == ""


# ---------- The version in force at a moment (PRINT-19, PROFILE-2) ----------


def at(minutes):
    return timezone.now().replace(microsecond=0) - datetime.timedelta(minutes=minutes)


def test_print_19_no_letterhead_before_the_first_save(workshop, branch):
    first = LetterheadFactory(workshop=workshop, branch=branch, saved_at=at(10))

    assert letterhead_at(workshop, branch, at(20)) is None
    assert letterhead_at(workshop, branch, at(10)) == first


def test_print_19_the_newest_version_saved_at_or_before_the_moment(workshop, branch):
    first = LetterheadFactory(workshop=workshop, branch=branch, saved_at=at(30))
    second = LetterheadFactory(workshop=workshop, branch=branch, saved_at=at(20))

    assert letterhead_at(workshop, branch, at(25)) == first
    assert letterhead_at(workshop, branch, at(20)) == second
    assert letterhead_at(workshop, branch, at(5)) == second
    assert letterhead_at(workshop, branch) == second


def test_print_19_the_moment_saved_counts_not_the_key(workshop, branch):
    """A form opened earlier and saved later has the older key: the later save is newer."""
    opened_first, opened_second = uuid.uuid7(), uuid.uuid7()
    LetterheadFactory(id=opened_second, workshop=workshop, branch=branch, saved_at=at(20))
    saved_last = LetterheadFactory(
        id=opened_first, workshop=workshop, branch=branch, saved_at=at(10)
    )

    assert letterhead_at(workshop, branch) == saved_last


def test_profile_2_never_another_branchs_or_workshops_letterhead(workshop, branch):
    LetterheadFactory(workshop=workshop, branch=BranchFactory(workshop=workshop))
    LetterheadFactory()

    assert letterhead_at(workshop, branch) is None


def test_the_letterhead_comes_without_its_logos_bytes(workshop, branch):
    save_letterhead(workshop, branch, uuid.uuid7(), changes={}, logo=A_LOGO)

    found = letterhead_at(workshop, branch)

    assert found.get_deferred_fields() == {"logo"}
    assert found.has_logo


def test_profile_17_a_logos_bytes_only_for_its_own_workshop_and_branch(workshop, branch):
    saved = save_letterhead(workshop, branch, uuid.uuid7(), changes={}, logo=A_LOGO)
    words_only = LetterheadFactory(workshop=workshop, branch=branch)

    assert logo_of(workshop, branch, saved.pk) == (A_LOGO.data, "png")
    assert logo_of(workshop, branch, words_only.pk) is None
    assert logo_of(workshop, BranchFactory(workshop=workshop), saved.pk) is None
    assert logo_of(WorkshopFactory(), branch, saved.pk) is None


def test_profile_15_a_saved_version_is_found_by_its_key(workshop, branch):
    saved = LetterheadFactory(workshop=workshop, branch=branch)

    assert saved_letterhead(workshop, branch, saved.pk) == saved
    assert saved_letterhead(workshop, branch, uuid.uuid7()) is None
