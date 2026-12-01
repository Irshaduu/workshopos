"""The sign-in pages (apps/accounts/views.py, forms.py, middleware.py and templates).

The rules themselves are tested at their services and backend; these tests
check the pages' wiring and what each page says.
"""

import re
import uuid
from datetime import timedelta

import pytest
from django.contrib.auth.models import AnonymousUser
from django.contrib.auth.signals import user_login_failed
from django.contrib.messages.storage.fallback import FallbackStorage
from django.core import mail
from django.db.models import F
from django.utils import timezone
from django.views.debug import ExceptionReporter

from apps.accounts import views
from apps.accounts.models import CodeKind, SignInCode, WrongDeviceCode
from apps.accounts.services import count_wrong_device_code, link_device
from apps.accounts.sessions import SessionStore
from apps.accounts.tests.factories import MembershipFactory
from apps.workshops.tests.factories import WorkshopFactory

STEP_1 = "/sign-in/"
CODE_STEP = "/sign-in/code/"
HOME = "/"
OWNER_EMAIL = "ravi@example.com"
DOES_NOT_WORK = "That code does not work. Check the letters, or ask an owner for a new one."
BROKEN_MAILER = {"default": {"BACKEND": "apps.accounts.tests.test_sign_in_codes.BrokenMailer"}}


@pytest.fixture
def workshop():
    return WorkshopFactory(short_code="ab")


@pytest.fixture
def owner(workshop):
    return MembershipFactory(owner=True, workshop=workshop, user__email=OWNER_EMAIL).user


@pytest.fixture
def floor(workshop):
    return MembershipFactory(workshop=workshop, user__username="ab.floor")


def device_code_for(login, owner):
    """A new device code for this login, as New code makes it."""
    code, _ = link_device(login, uuid.uuid7(), by=owner)
    return code


def code_in_last_email():
    return re.fullmatch(r"(\d{6}) is your sign-in code", mail.outbox[-1].subject).group(1)


def signed_in(client):
    return "_auth_user_id" in client.session


def page(response):
    return response.content.decode()


def wrong_codes(client, times):
    for _ in range(times):
        client.post(STEP_1, {"who": "BCDF-BCDF"})


@pytest.mark.django_db
def test_sign_1_one_sign_in_page_names_no_role_and_links_nowhere(client):
    html = page(client.get(STEP_1))

    assert "Email or device code" in html
    assert "<a " not in html
    for word in ["Owner", "Office", "Floor", "admin", "password"]:
        assert word not in html


@pytest.mark.django_db
def test_sign_2_an_email_goes_on_to_a_code_and_a_device_code_signs_in_at_once(client, owner, floor):
    assert client.post(STEP_1, {"who": OWNER_EMAIL}).url == CODE_STEP
    client.cookies.clear()

    assert client.post(STEP_1, {"who": device_code_for(floor, owner)}).url == HOME
    assert signed_in(client)


@pytest.mark.django_db
def test_sign_3_an_owner_signs_in_with_the_code_from_the_email(client, owner):
    client.post(STEP_1, {"who": OWNER_EMAIL})

    response = client.post(CODE_STEP, {"code": code_in_last_email()})

    assert response.url == HOME
    assert signed_in(client)


@pytest.mark.django_db
def test_sign_6_office_and_floor_sign_in_with_a_device_code(client, owner, floor):
    client.post(STEP_1, {"who": device_code_for(floor, owner)})

    assert client.session["_auth_user_id"] == str(floor.user.pk)


@pytest.mark.django_db
@pytest.mark.parametrize("typed", ["{}", " {} ", "{lower}", "{half}-{rest}", "{half} {rest}"])
def test_sign_52_capitals_spaces_and_the_dash_never_matter(client, owner, floor, typed):
    code = device_code_for(floor, owner)
    shown = typed.format(code, lower=code.lower(), half=code[:4].lower(), rest=code[4:])

    client.post(STEP_1, {"who": shown})

    assert signed_in(client)


@pytest.mark.django_db
def test_sign_55_a_code_that_fails_gets_one_answer_whatever_the_reason(client, owner, floor):
    used = device_code_for(floor, owner)
    client.post(STEP_1, {"who": used})
    client.logout()
    ended = device_code_for(floor, owner)
    SignInCode.objects.filter(kind=CodeKind.DEVICE, used_at=None).update(ends_at=timezone.now())
    office = MembershipFactory(workshop=floor.workshop)
    turned_off = device_code_for(office, owner)
    office.user.is_active = False
    office.user.save()

    for typed in [used, ended, turned_off, "BCDFBCDF", "ab.floor", "1234"]:
        client.cookies.clear()
        html = page(client.post(STEP_1, {"who": typed}))

        assert DOES_NOT_WORK in html
        assert not signed_in(client)


@pytest.mark.django_db
def test_sign_55_what_was_typed_stays_in_the_box(client):
    html = page(client.post(STEP_1, {"who": "bcdf-ghjx"}))

    assert 'value="bcdf-ghjx"' in html
    assert 'aria-invalid="true"' in html


@pytest.mark.django_db
def test_sign_55_a_code_that_cannot_be_one_counts_nothing(client):
    for _ in range(6):
        client.post(STEP_1, {"who": "ab.floor"})

    assert WrongDeviceCode.objects.count() == 0
    assert "Too many wrong codes" not in page(client.post(STEP_1, {"who": "ab.floor"}))


@pytest.mark.django_db
def test_sign_56_a_browser_waits_after_5_wrong_codes_and_is_told_until_when(client, owner, floor):
    wrong_codes(client, 5)
    right = device_code_for(floor, owner)

    response = client.post(STEP_1, {"who": right}, follow=True)

    assert "Too many wrong codes on this device. Try again in 15 minutes." in page(response)
    assert not signed_in(client)
    # Nothing was checked: the code still works on another device.
    client.cookies.clear()
    client.post(STEP_1, {"who": right})
    assert signed_in(client)


@pytest.mark.django_db
def test_sign_56_the_fifth_wrong_code_says_wait_at_once(client):
    wrong_codes(client, 4)

    response = client.post(STEP_1, {"who": "BCDF-BCDF"}, follow=True)

    # Said at once, so nobody asks an owner for a code that would end before the wait.
    assert "Too many wrong codes on this device. Try again in 15 minutes." in page(response)
    assert DOES_NOT_WORK not in page(response)


@pytest.mark.django_db
def test_sign_57_the_wrong_code_that_makes_20_says_paused_at_once(client):
    for _ in range(19):
        count_wrong_device_code()

    response = client.post(STEP_1, {"who": "BCDF-BCDF"}, follow=True)

    words = "Device codes are paused after many wrong tries. Try again in 15 minutes."
    assert words in page(response)
    assert DOES_NOT_WORK not in page(response)


@pytest.mark.django_db
def test_sign_56_a_waiting_browser_still_sends_an_owner_to_the_emailed_code(client, owner):
    wrong_codes(client, 5)

    assert client.post(STEP_1, {"who": OWNER_EMAIL}).url == CODE_STEP
    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_sign_56_the_wait_ends_15_minutes_after_the_fifth_wrong_code(client, owner, floor):
    wrong_codes(client, 5)
    session = client.session
    earlier = timezone.now() - timedelta(minutes=15)
    session[views.WRONG_DEVICE_CODES] = [earlier.isoformat()] * 5
    session.save()

    client.post(STEP_1, {"who": device_code_for(floor, owner)})

    assert signed_in(client)


@pytest.mark.django_db
def test_sign_57_the_whole_server_pauses_after_20_wrong_codes_from_anywhere(client, owner, floor):
    for _ in range(20):
        client.cookies.clear()
        wrong_codes(client, 1)
    right = device_code_for(floor, owner)
    client.cookies.clear()

    response = client.post(STEP_1, {"who": right}, follow=True)

    words = "Device codes are paused after many wrong tries. Try again in 15 minutes."
    assert words in page(response)
    assert not signed_in(client)


@pytest.mark.django_db
def test_sign_57_the_pause_leaves_signed_in_devices_and_owners_codes_alone(client, owner, floor):
    signed_in_floor = client.__class__()
    signed_in_floor.force_login(floor.user)
    for _ in range(20):
        count_wrong_device_code()

    assert signed_in_floor.get(HOME).status_code == 200
    client.post(STEP_1, {"who": OWNER_EMAIL})
    client.post(CODE_STEP, {"code": code_in_last_email()})
    assert signed_in(client)


@pytest.mark.django_db
def test_sign_57_after_the_pause_a_right_code_works_again(client, owner, floor):
    for _ in range(20):
        count_wrong_device_code()
    WrongDeviceCode.objects.update(typed_at=timezone.now() - timedelta(minutes=15))

    client.post(STEP_1, {"who": device_code_for(floor, owner)})

    assert signed_in(client)


@pytest.mark.django_db
def test_sign_60_a_code_in_the_address_signs_nobody_in(client, owner, floor):
    code = device_code_for(floor, owner)

    response = client.get(f"{STEP_1}?who={code}")

    assert response.status_code == 200
    assert code not in page(response)
    assert not signed_in(client)


@pytest.mark.django_db
def test_sign_60_the_box_never_reaches_an_error_report(rf):
    request = rf.post(STEP_1, {"who": "BCDFGHJK"})
    request.user = AnonymousUser()
    request.session = SessionStore()
    request._messages = FallbackStorage(request)

    views.sign_in(request)

    assert request.sensitive_post_parameters == ("who",)


def sign_in_request(rf, typed):
    request = rf.post(STEP_1, {"who": typed})
    request.user = AnonymousUser()
    request.session = SessionStore()
    request._messages = FallbackStorage(request)
    return request


@pytest.mark.django_db
def test_sign_60_an_error_while_a_code_is_checked_shows_no_code_in_its_report(rf, monkeypatch):
    # Every frame that holds the code hides it: the view, Django's authenticate, our
    # backend, the service and transaction.atomic's wrapper around it.
    def broken(code):
        raise RuntimeError("The database went away.")

    monkeypatch.setattr("apps.accounts.services.code_hash", broken)
    request = sign_in_request(rf, "BCDF-GHJK")

    with pytest.raises(RuntimeError) as failed:
        views.sign_in(request)

    report = ExceptionReporter(request, failed.type, failed.value, failed.tb).get_traceback_text()
    assert "The database went away." in report
    assert "BCDFGHJK" not in report
    assert "BCDF-GHJK" not in report


@pytest.mark.django_db
def test_sign_60_a_failed_code_reaches_djangos_failed_sign_in_signal_masked(client):
    told = []

    def receiver(sender, credentials, **kwargs):
        told.append(credentials)

    user_login_failed.connect(receiver)
    try:
        client.post(STEP_1, {"who": "BCDF-BCDF"})
    finally:
        user_login_failed.disconnect(receiver)

    assert told == [{"device_code_secret": "********************"}]


@pytest.mark.django_db
def test_sign_60_nothing_saved_holds_the_plain_code(client, owner, floor):
    code = device_code_for(floor, owner)

    client.post(STEP_1, {"who": code})

    record = SignInCode.objects.get(kind=CodeKind.DEVICE)
    assert code not in record.code_hash
    session_data = str(dict(client.session.items()))
    assert code not in session_data
    assert code.lower() not in session_data


@pytest.mark.django_db
def test_sign_61_the_device_says_once_what_it_became(client, owner, floor):
    response = client.post(STEP_1, {"who": device_code_for(floor, owner)}, follow=True)

    words = "This device is now Floor. If that is wrong, tell an owner."
    assert words in page(response)
    assert words not in page(client.get(HOME))


@pytest.mark.django_db
@pytest.mark.parametrize("step", [STEP_1, CODE_STEP])
def test_sign_12_someone_already_signed_in_goes_to_the_home_page(client, floor, step):
    client.force_login(floor.user)

    assert client.get(step).url == HOME


@pytest.mark.django_db
def test_sign_13_a_device_code_goes_on_to_the_page_first_asked_for(client, owner, floor):
    response = client.post(STEP_1, {"who": device_code_for(floor, owner), "next": "/health/"})

    assert response.url == "/health/"


@pytest.mark.django_db
def test_sign_13_a_page_on_another_site_is_never_opened_after_signing_in(client, owner, floor):
    response = client.post(
        STEP_1, {"who": device_code_for(floor, owner), "next": "https://another.example/"}
    )

    assert response.url == HOME


@pytest.mark.django_db
def test_sign_13_the_page_first_asked_for_is_kept_through_a_wrong_code(client, owner, floor):
    html = page(client.post(STEP_1, {"who": "BCDFBCDF", "next": "/health/"}))

    assert 'name="next" value="/health/"' in html


def the_answer(response, email):
    """The page that an email was answered with, without the email itself and the form's
    token, which differ on every visit."""
    main = re.search(r'<main class="signin">.*</main>', page(response), re.S).group(0)
    return re.sub(r'name="csrfmiddlewaretoken" value="[^"]+"', "", main.replace(email, "EMAIL"))


def a_minute_later(client):
    """This browser's last ask, and every code made, a minute older, so Send a new code
    sends again (SIGN-20, SIGN-21)."""
    session = client.session
    session[views.ASKED] = [(timezone.now() - timedelta(minutes=1)).isoformat()]
    session.save()
    SignInCode.objects.update(created_at=F("created_at") - timedelta(minutes=1))


@pytest.mark.django_db
def test_sign_15_the_email_step_gives_one_answer_whatever_was_typed(client, owner):
    answers = []
    for email in [OWNER_EMAIL, "nobody@example.com"]:
        client.cookies.clear()
        answers.append(the_answer(client.post(STEP_1, {"who": email}, follow=True), email))

    assert answers[0] == answers[1]
    assert "If <strong>EMAIL</strong> belongs to an owner, a code is on its way." in answers[0]
    # Nothing went wrong, so the page has no coloured box (docs/DESIGN.md).
    assert 'class="notice' not in answers[0]
    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_sign_15_send_a_new_code_says_one_is_on_its_way_whatever_was_typed(client, owner):
    answers = []
    for email in [OWNER_EMAIL, "nobody@example.com"]:
        client.cookies.clear()
        client.post(STEP_1, {"who": email})
        a_minute_later(client)
        answers.append(the_answer(client.post(STEP_1, {"who": email}, follow=True), email))

    assert answers[0] == answers[1]
    assert "You asked for a new code. You can ask for another one once a minute." in answers[0]
    assert len(mail.outbox) == 2


@pytest.mark.django_db
def test_sign_15_an_email_with_no_owner_gets_the_same_wrong_code_answers(client):
    client.post(STEP_1, {"who": "nobody@example.com"})

    assert "Wrong code. 4 tries left." in page(client.post(CODE_STEP, {"code": "123456"}))


@pytest.mark.django_db
def test_sign_15_a_floor_logins_email_gets_no_code(client, floor):
    floor.user.email = "floor@example.com"
    floor.user.save()

    client.post(STEP_1, {"who": "floor@example.com"})

    assert len(mail.outbox) == 0


@pytest.mark.django_db
def test_sign_21_this_browser_is_told_when_it_asked_too_often(client, owner):
    client.post(STEP_1, {"who": OWNER_EMAIL})

    html = page(client.post(STEP_1, {"who": OWNER_EMAIL}, follow=True))

    assert "A code was asked for on this device a moment ago." in html
    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_sign_21_the_browsers_limit_says_the_same_for_an_email_with_no_owner(client):
    client.post(STEP_1, {"who": "nobody@example.com"})

    html = page(client.post(STEP_1, {"who": "nobody@example.com"}, follow=True))

    assert "A code was asked for on this device a moment ago." in html


@pytest.mark.django_db
def test_sign_22_a_wrong_code_says_how_many_tries_are_left(client, owner):
    client.post(STEP_1, {"who": OWNER_EMAIL})

    assert "Wrong code. 4 tries left." in page(client.post(CODE_STEP, {"code": "000000"}))


@pytest.mark.django_db
def test_sign_22_the_fifth_wrong_code_goes_back_to_step_1_with_the_email_kept(client, owner):
    client.post(STEP_1, {"who": OWNER_EMAIL})
    right = code_in_last_email()
    wrong = "000000" if right != "000000" else "111111"
    for _ in range(4):
        client.post(CODE_STEP, {"code": wrong})

    response = client.post(CODE_STEP, {"code": wrong}, follow=True)

    html = page(response)
    assert response.redirect_chain[-1][0] == STEP_1
    assert "That code no longer works. Press Continue to get a new one." in html
    assert f'value="{OWNER_EMAIL}"' in html


@pytest.mark.django_db
def test_sign_23_a_wrong_code_stays_in_its_box(client, owner):
    client.post(STEP_1, {"who": OWNER_EMAIL})

    assert 'value="000000"' in page(client.post(CODE_STEP, {"code": "000000"}))


@pytest.mark.django_db
def test_a_code_that_is_not_6_digits_spends_no_try(client, owner):
    client.post(STEP_1, {"who": OWNER_EMAIL})

    assert "The code has 6 digits." in page(client.post(CODE_STEP, {"code": "12"}))
    assert "Wrong code. 4 tries left." in page(client.post(CODE_STEP, {"code": "000000"}))


@pytest.mark.django_db
def test_sign_25_the_page_says_when_the_email_did_not_go_out(client, owner, settings):
    settings.MAILERS = BROKEN_MAILER

    response = client.post(STEP_1, {"who": OWNER_EMAIL}, follow=True)

    html = page(response)
    assert response.redirect_chain[-1][0] == STEP_1
    assert "The email did not go out, so no code was sent." in html
    assert f'value="{OWNER_EMAIL}"' in html
    # It spent no limit of this browser either: the next try is not told to wait.
    again = page(client.post(STEP_1, {"who": OWNER_EMAIL}, follow=True))
    assert "a moment ago" not in again


@pytest.mark.django_db
def test_sign_26_the_code_step_cannot_be_opened_without_step_1(client):
    assert client.get(CODE_STEP).url == STEP_1


@pytest.mark.django_db
def test_the_password_step_is_gone(client):
    assert client.get("/sign-in/password/").status_code == 404


@pytest.mark.django_db
def test_sign_37_closing_the_browser_does_not_sign_a_person_out(client, owner, floor):
    response = client.post(STEP_1, {"who": device_code_for(floor, owner)})

    assert response.cookies["sessionid"]["max-age"] == 60 * 60 * 24 * 40


@pytest.mark.django_db
def test_sign_38_a_change_sent_after_the_session_ended_is_said_not_saved(client):
    response = client.post(HOME, {"anything": "typed"})

    assert response.url == f"{STEP_1}?next={HOME}"
    html = page(client.get(response.url))
    assert "your last change was not saved" in html
    assert "your last change was not saved" not in page(client.get(STEP_1))


@pytest.mark.django_db
def test_sign_38_a_visitor_who_only_opened_a_page_is_told_nothing_was_lost(client):
    response = client.get(HOME)

    assert "not saved" not in page(client.get(response.url))


@pytest.mark.django_db
def test_sign_39_a_request_from_inside_a_page_sends_the_whole_page_to_sign_in(client):
    inside = {"HX-Request": "true", "HX-Current-URL": "http://testserver/job-cards/new/"}

    response = client.get(HOME, headers=inside)

    # A 204 carries no part of a page, and htmx's docs ask for a 2xx with HX-Redirect.
    assert response.status_code == 204
    assert response.content == b""
    assert response["HX-Redirect"] == f"{STEP_1}?next=/job-cards/new/"


@pytest.mark.django_db
def test_sign_39_the_page_to_go_back_to_is_always_on_this_site(client):
    elsewhere = {"HX-Request": "true", "HX-Current-URL": "https://elsewhere.example/job-cards/"}

    response = client.get(HOME, headers=elsewhere)

    assert response["HX-Redirect"] == f"{STEP_1}?next=/"


@pytest.mark.django_db
def test_sign_39_a_page_with_no_htmx_header_still_goes_to_sign_in_itself(client):
    response = client.get(HOME, headers={"HX-Current-URL": "http://testserver/job-cards/new/"})

    assert response.status_code == 302
    assert response.url == f"{STEP_1}?next={HOME}"


@pytest.mark.django_db
def test_the_sign_in_pages_are_never_kept_by_the_browser(client):
    assert "no-store" in client.get(STEP_1)["Cache-Control"]
