"""The Workshop profile's page (apps/billing/views.py, docs/rules/workshop-profile.md): its
wiring, what it says, and the logo's picture. The rules are tested at the service and the logo's
checks (apps/workshops/tests/); who may open each address is in tests/test_permissions.py.

Fake details only, like 90000 00001.
"""

import io
import uuid

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from apps.accounts.models import Role
from apps.billing.forms import CHOOSE_AGAIN
from apps.workshops.models import Letterhead
from apps.workshops.services import TYPED_BOXES
from apps.workshops.tests.factories import BranchFactory, LetterheadFactory

pytestmark = pytest.mark.django_db

PAGE = "/profile/"


def save_address(key=None):
    return reverse("billing:workshop_profile_save", args=[key or uuid.uuid7()])


def sent(opened=None, **typed):
    """What the page's form sends: each box's opening value, from the version the page opened
    with, and what is in each box now, the opening value unless typed."""
    data = {}
    for box in TYPED_BOXES:
        opening = getattr(opened, box) if opened is not None else ""
        data[f"initial-{box}"] = opening
        data[box] = typed.pop(box, opening)
    return data | typed


def a_png(size=(400, 100)):
    buffer = io.BytesIO()
    Image.new("RGBA", size, (35, 38, 43, 255)).save(buffer, "PNG")
    return SimpleUploadedFile("logo.png", buffer.getvalue(), content_type="image/png")


def versions(place):
    return Letterhead.objects.for_workshop(place.workshop).for_branch(place.branch)


def html_of(response):
    return response.content.decode()


def notices(response):
    return [str(message) for message in response.context["messages"]]


@pytest.fixture
def signed_in(client, owner):
    client.force_login(owner.by)
    return client


# ---------- The page (PROFILE-16) ----------


def test_profile_16_with_no_letterhead_the_page_says_bills_print_the_name(signed_in, owner):
    html = html_of(signed_in.get(PAGE))

    assert "No letterhead yet, so bills print the workshop's name." in html
    assert f'<p class="sheet-name">{owner.workshop.name}</p>' in html
    assert "sheet-foot" not in html


def test_profile_16_the_page_shows_the_letterhead_as_it_prints(signed_in, owner):
    LetterheadFactory(workshop=owner.workshop, branch=owner.branch)

    html = html_of(signed_in.get(PAGE))

    assert "<span>1 Example Road, Sample Nagar</span>" in html
    assert "<span>Phone: +91 90000 00001</span>" in html
    assert "<span>office@example.com</span>" in html
    assert "please contact:<span>Anil KP, +91 90000 00002</span>" in html
    assert "No letterhead yet" not in html


def test_profile_16_the_page_opens_with_the_newest_versions_boxes(signed_in, owner):
    LetterheadFactory(workshop=owner.workshop, branch=owner.branch, phone="+91 90000 00009")

    form = signed_in.get(PAGE).context["form"]

    assert form["phone"].value() == "+91 90000 00009"
    assert form["address"].value() == "1 Example Road, Sample Nagar\nMalappuram, Kerala 676000"


def test_profile_15_the_form_sends_to_a_new_versions_key(signed_in):
    response = signed_in.get(PAGE)

    assert f'action="{save_address(response.context["key"])}"' in html_of(response)


def test_profile_12_remove_the_logo_shows_only_when_there_is_a_logo(signed_in, owner):
    assert 'name="remove_logo"' not in html_of(signed_in.get(PAGE))

    LetterheadFactory(
        workshop=owner.workshop,
        branch=owner.branch,
        logo=b"\x89PNG",
        logo_kind="png",
        logo_width=800,
        logo_height=182,
    )

    assert 'name="remove_logo"' in html_of(signed_in.get(PAGE))


# ---------- Saving (PROFILE-12 to PROFILE-15) ----------


def test_profile_13_a_save_keeps_a_version_and_says_so(signed_in, owner):
    response = signed_in.post(
        save_address(), sent(phone="+91 90000 00001", logo=a_png()), follow=True
    )

    assert response.redirect_chain == [(PAGE, 302)]
    assert notices(response) == ["Workshop profile saved."]
    saved = versions(owner).get()
    assert saved.phone == "+91 90000 00001"
    assert (saved.logo_kind, saved.logo_width, saved.logo_height) == ("png", 400, 100)


def test_profile_14_a_save_with_no_change_says_nothing_was_saved(signed_in, owner):
    opened = LetterheadFactory(workshop=owner.workshop, branch=owner.branch)

    response = signed_in.post(save_address(), sent(opened), follow=True)

    assert notices(response) == ["Nothing changed, so nothing was saved."]
    assert list(versions(owner)) == [opened]


def test_profile_14_a_save_keeps_another_owners_newer_change(signed_in, owner):
    opened = LetterheadFactory(workshop=owner.workshop, branch=owner.branch)
    # Another owner saved a new phone after this page opened.
    LetterheadFactory(workshop=owner.workshop, branch=owner.branch, phone="+91 90000 00009")

    signed_in.post(save_address(), sent(opened, email="a@example.com"))

    newest = versions(owner).order_by("-saved_at", "-id").first()
    assert (newest.phone, newest.email) == ("+91 90000 00009", "a@example.com")


def test_profile_15_a_double_send_keeps_one_version(signed_in, owner):
    address = save_address()

    signed_in.post(address, sent(phone="+91 90000 00001"), follow=True)
    response = signed_in.post(address, sent(phone="+91 90000 00001"), follow=True)

    assert notices(response) == ["Workshop profile saved."]
    assert versions(owner).count() == 1


def test_profile_15_an_old_page_with_something_else_in_it_says_it_was_not_saved(signed_in, owner):
    # Like the page brought back by Back after its save: its key is used already.
    address = save_address()
    signed_in.post(address, sent(phone="+91 90000 00001"), follow=True)

    response = signed_in.post(address, sent(phone="+91 90000 00009"), follow=True)

    assert response.redirect_chain == [(PAGE, 302)]
    assert notices(response) == [
        "This page was saved already, so what you typed in it after that was not saved. Here it is "
        "as it is now."
    ]
    assert versions(owner).get().phone == "+91 90000 00001"
    assert response.context["form"]["phone"].value() == "+91 90000 00001"


def test_profile_15_a_box_put_back_on_an_old_page_is_never_answered_as_saved(signed_in, owner):
    signed_in.post(save_address(), sent(phone="+91 90000 00001"), follow=True)
    address = save_address()
    opened = {"initial-phone": "+91 90000 00001"}
    signed_in.post(address, sent(phone="+91 90000 00009", **opened), follow=True)

    response = signed_in.post(address, sent(phone="+91 90000 00001", **opened), follow=True)

    assert notices(response) == [
        "This page was saved already, so what you typed in it after that was not saved. Here it is "
        "as it is now."
    ]
    assert response.context["form"]["phone"].value() == "+91 90000 00009"


def test_profile_5_a_refused_save_keeps_what_was_typed_beside_its_error(signed_in, owner):
    response = signed_in.post(save_address(), sent(phone="12345", email="a@example.com"))

    html = html_of(response)
    assert response.status_code == 200
    assert '<p class="field__error" id="id_phone_error">' in html
    assert "A phone is 7 to 15 digits, like +91 90000 00001." in html
    assert 'value="a@example.com"' in html
    assert 'aria-invalid="true"' in html
    assert not versions(owner).exists()


def test_profile_12_a_refused_save_asks_for_a_fine_logo_again(signed_in, owner):
    response = signed_in.post(save_address(), sent(phone="12345", logo=a_png()))

    assert response.context["form"].errors["logo"] == [CHOOSE_AGAIN]
    assert not versions(owner).exists()


def test_profile_8_a_file_that_is_no_logo_is_refused_in_words(signed_in, owner):
    text = SimpleUploadedFile("logo.png", b"Workshop A", content_type="image/png")

    response = signed_in.post(save_address(), sent(logo=text))

    assert response.context["form"].errors["logo"] == [
        "This file is not a PNG or a JPEG. Choose the logo's PNG or JPEG file."
    ]
    assert not versions(owner).exists()


def test_profile_12_a_new_logo_with_remove_the_logo_is_refused(signed_in, owner):
    opened = LetterheadFactory(
        workshop=owner.workshop,
        branch=owner.branch,
        logo=b"\x89PNG",
        logo_kind="png",
        logo_width=800,
        logo_height=182,
    )

    response = signed_in.post(save_address(), sent(opened, logo=a_png(), remove_logo="on"))

    assert response.context["form"].errors["remove_logo"] == [
        "Choose a new logo or remove the logo, not both."
    ]
    assert list(versions(owner)) == [opened]


def test_profile_7_a_contacts_name_with_no_phone_is_refused_beside_the_phone(signed_in, owner):
    response = signed_in.post(save_address(), sent(contact_name="Anil KP"))

    assert response.context["form"].errors["contact_phone"] == [
        "Type the contact's phone too, or leave the name empty."
    ]


def test_profile_7_a_name_put_over_another_owners_save_with_no_phone_is_refused(signed_in, owner):
    opened = LetterheadFactory(workshop=owner.workshop, branch=owner.branch)
    # After this page opened, another owner took the contact away, name and phone.
    LetterheadFactory(
        workshop=owner.workshop, branch=owner.branch, contact_name="", contact_phone=""
    )

    # This page changes only the name, so the newest version's empty phone stays.
    response = signed_in.post(save_address(), sent(opened, contact_name="Ravi Menon"))

    assert response.context["form"].errors["contact_phone"] == [
        "Type the contact's phone too, or leave the name empty."
    ]
    assert versions(owner).count() == 2


def test_a_get_of_the_saving_address_goes_to_the_page(signed_in):
    assert signed_in.get(save_address()).url == PAGE


# ---------- The logo's picture (PROFILE-17) ----------


def test_profile_17_the_logos_picture_comes_with_its_type(signed_in, owner):
    version = LetterheadFactory(
        workshop=owner.workshop,
        branch=owner.branch,
        logo=b"\xff\xd8 a jpeg",
        logo_kind="jpeg",
        logo_width=400,
        logo_height=400,
    )

    response = signed_in.get(reverse("billing:logo", args=[version.pk]))

    assert response.status_code == 200
    assert response["Content-Type"] == "image/jpeg"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response.content == b"\xff\xd8 a jpeg"


def test_profile_17_a_version_with_no_logo_has_no_picture(signed_in, owner):
    version = LetterheadFactory(workshop=owner.workshop, branch=owner.branch)

    assert signed_in.get(reverse("billing:logo", args=[version.pk])).status_code == 404


def test_profile_2_another_branchs_logo_is_not_found(signed_in, owner):
    theirs = LetterheadFactory(
        workshop=owner.workshop,
        branch=BranchFactory(workshop=owner.workshop),
        logo=b"\x89PNG",
        logo_kind="png",
        logo_width=8,
        logo_height=8,
    )

    assert signed_in.get(reverse("billing:logo", args=[theirs.pk])).status_code == 404


# ---------- The menu (ROLE-12, ROLE-32) ----------


def test_profile_1_owners_find_the_workshop_profile_in_administration(signed_in):
    html = html_of(signed_in.get("/"))

    assert f'<a class="menu-link" href="{PAGE}">' in html
    assert html.index("Administration") < html.index("Workshop profile")


@pytest.mark.parametrize("role", [Role.OFFICE, Role.FLOOR])
def test_profile_1_other_roles_see_no_door_to_the_workshop_profile(client, role):
    from apps.billing.tests.conftest import Place

    client.force_login(Place(role).by)

    assert f'href="{PAGE}"' not in html_of(client.get("/"))


def test_profile_14_a_box_that_differs_only_in_line_breaks_or_spaces_is_no_change():
    from apps.billing.forms import WorkshopProfileForm

    opened = Letterhead(
        address="1 Example Road, Sample Nagar\nMalappuram, Kerala 676000",
        phone="+91 90000 00001",
    )
    # A browser may send the address's line breaks as CRLF and its opening value as LF.
    data = sent(opened, address=opened.address.replace("\n", "\r\n"), phone="+91  90000 00001")
    form = WorkshopProfileForm(data, letterhead=opened)

    assert form.is_valid(), form.errors
    assert form.changes() == {}


def test_profile_12_the_both_logos_error_shows_when_the_logo_went_meanwhile(signed_in, owner):
    # The page opened with a logo; another owner removed it before this save.
    response = signed_in.post(save_address(), sent(logo=a_png(), remove_logo="on"))

    assert "Choose a new logo or remove the logo, not both." in html_of(response)


def test_profile_6_the_email_is_one_email_address_up_to_60_characters(signed_in, owner):
    for email in ("not an email", f"{'a' * 49}@example.com"):
        response = signed_in.post(save_address(), sent(email=email))

        assert "email" in response.context["form"].errors
    assert not versions(owner).exists()
