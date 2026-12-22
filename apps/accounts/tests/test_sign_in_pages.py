"""The sign-in pages (apps/accounts/views.py, forms.py, middleware.py and templates).

The rules themselves are tested at their services and backend; these tests
check the pages' wiring and what each page says.
"""

import re
from datetime import timedelta

import pytest
from django.contrib.auth.models import AnonymousUser
from django.contrib.auth.signals import user_login_failed
from django.contrib.messages.storage.fallback import FallbackStorage
from django.core import mail
from django.db.models import F
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.debug import ExceptionReporter

from apps.accounts import views
from apps.accounts.models import CodeKind, SignInCode, WrongDeviceCode
from apps.accounts.selectors import NEXT_MAX_LENGTH
from apps.accounts.services import count_wrong_device_code, new_device_code, send_sign_in_code
from apps.accounts.sessions import SessionStore
from apps.accounts.tests.factories import DeviceCodeFactory, MembershipFactory, UserFactory
from apps.workshops.tests.factories import WorkshopFactory

STEP_1 = "/sign-in/"
CODE_STEP = "/sign-in/code/"
HOME = "/"
OWNER_EMAIL = "ravi@example.com"
DOES_NOT_WORK = "That code does not work. Check the letters, or ask an owner for a new one."
NO_OWNER = "No owner signs in with this email. Check it, or try another one."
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
    """A device code this owner made, which lets a device in as this login. New code
    itself, with the login it makes, is tested in test_device_codes.py."""
    code = new_device_code()
    DeviceCodeFactory(user=login.user, made_by=owner, code=code)
    return code


def code_in_last_email():
    return re.fullmatch(r"(\d{6}) is your sign-in code", mail.outbox[-1].subject).group(1)


def signed_in(client):
    return "_auth_user_id" in client.session


def page(response):
    return response.content.decode()


def without_the_hidden_notice(html):
    """The page without the notice that waits, hidden, at its end (components/not_sent.html)."""
    return html[: html.index('<div class="notice notice--danger notice--over" id="not-sent"')]


def wrong_codes(client, times):
    for _ in range(times):
        client.post(STEP_1, {"who": "BCDF-BCDF"})


def wrong_emails(client, times):
    for n in range(times):
        client.post(STEP_1, {"who": f"nobody{n}@example.com"})


def clock(moment):
    """A wait's end as the page shows it: India time, rounded up to the next whole minute,
    like 2:43 PM (SIGN-68)."""
    local = timezone.localtime(moment)
    if local.second or local.microsecond:
        local = local.replace(second=0, microsecond=0) + timedelta(minutes=1)
    return f"{local.hour % 12 or 12}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}"


def first_kept(client, key):
    """The oldest time this browser's session keeps under this key."""
    return parse_datetime(client.session[key][0])


def kept_wrong_emails(client):
    """The times this browser's session keeps for its wrong emails (SIGN-67)."""
    return [parse_datetime(value) for value in client.session[views.WRONG_EMAILS]]


def keep_wrong_emails(client, times):
    session = client.session
    session[views.WRONG_EMAILS] = [time.isoformat() for time in times]
    session.save()


def a_minute_passes_for_wrong_emails(client):
    keep_wrong_emails(client, [time - timedelta(minutes=1) for time in kept_wrong_emails(client)])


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

    ends = first_kept(client, views.WRONG_DEVICE_CODES) + timedelta(minutes=15)
    assert f"Too many wrong codes on this device. Try again after {clock(ends)}." in page(response)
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
    ends = first_kept(client, views.WRONG_DEVICE_CODES) + timedelta(minutes=15)
    assert f"Too many wrong codes on this device. Try again after {clock(ends)}." in page(response)
    assert DOES_NOT_WORK not in page(response)


def paused_words():
    oldest = WrongDeviceCode.objects.order_by("typed_at").first().typed_at
    ends = clock(oldest + timedelta(minutes=15))
    return f"Device codes are paused after many wrong tries. Try again after {ends}."


@pytest.mark.django_db
def test_sign_57_the_wrong_code_that_makes_20_says_paused_at_once(client):
    for _ in range(19):
        count_wrong_device_code()

    response = client.post(STEP_1, {"who": "BCDF-BCDF"}, follow=True)

    assert paused_words() in page(response)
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

    assert paused_words() in page(response)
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


@pytest.mark.django_db
def test_sign_13_the_page_first_asked_for_is_kept_through_a_wrong_email(client):
    html = page(client.post(STEP_1, {"who": "nobody@example.com", "next": "/health/"}))

    assert 'name="next" value="/health/"' in html


def the_answer(response, email):
    """The page that an email was answered with, without the email itself and the form's
    token, which differ on every visit."""
    main = re.search(r'<main class="signin">.*</main>', page(response), re.S).group(0)
    return re.sub(r'name="csrfmiddlewaretoken" value="[^"]+"', "", main.replace(email, "EMAIL"))


def a_minute_later():
    """Every code made a minute older, so Send a new code sends again (SIGN-20)."""
    SignInCode.objects.update(created_at=F("created_at") - timedelta(minutes=1))


@pytest.mark.django_db
def test_sign_15_an_owners_email_goes_on_to_the_code_step_which_names_it(client, owner):
    response = client.post(STEP_1, {"who": OWNER_EMAIL}, follow=True)

    html = page(response)
    assert response.redirect_chain[-1][0] == CODE_STEP
    assert f"We sent a code to <strong>{OWNER_EMAIL}</strong>" in html
    # Nothing went wrong, so the page has no coloured box (docs/DESIGN.md).
    assert 'class="notice' not in without_the_hidden_notice(html)
    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_sign_15_any_other_email_is_told_so_and_stays_in_its_box(client):
    response = client.post(STEP_1, {"who": "nobody@example.com"})

    html = page(response)
    assert response.status_code == 200
    assert NO_OWNER in html
    assert 'value="nobody@example.com"' in html
    assert 'aria-invalid="true"' in html
    assert len(mail.outbox) == 0


@pytest.mark.django_db
def test_sign_15_a_turned_off_owner_and_logins_that_sign_in_otherwise_get_the_same_answer(
    client, workshop, floor
):
    MembershipFactory(
        owner=True, workshop=workshop, user__email="off@example.com", user__is_active=False
    )
    floor.user.email = "floor@example.com"
    floor.user.save()
    UserFactory(is_staff=True, email="staff@example.com")

    for email in ["off@example.com", "floor@example.com", "staff@example.com"]:
        assert NO_OWNER in page(client.post(STEP_1, {"who": email}))
    assert len(mail.outbox) == 0


@pytest.mark.django_db
def test_sign_15_send_a_new_code_says_a_new_code_was_sent(client, owner):
    client.post(STEP_1, {"who": OWNER_EMAIL})
    a_minute_later()

    html = page(client.post(STEP_1, {"who": OWNER_EMAIL}, follow=True))

    assert f"We sent a new code to <strong>{OWNER_EMAIL}</strong>" in html
    assert 'class="notice' not in without_the_hidden_notice(html)
    assert len(mail.outbox) == 2


@pytest.mark.django_db
def test_sign_26_an_email_with_no_owner_never_opens_the_code_step(client):
    client.post(STEP_1, {"who": "nobody@example.com"})

    assert client.get(CODE_STEP).url == STEP_1


@pytest.mark.django_db
def test_sign_67_the_fifth_wrong_email_says_wait_at_once_and_until_when(client):
    wrong_emails(client, 4)

    html = page(client.post(STEP_1, {"who": "nobody4@example.com"}))

    ends = first_kept(client, views.WRONG_EMAILS) + timedelta(minutes=15)
    assert f"Too many wrong emails on this device. Try again after {clock(ends)}." in html
    assert NO_OWNER not in html
    assert 'value="nobody4@example.com"' in html


@pytest.mark.django_db
def test_sign_67_while_it_waits_an_owners_email_waits_too_so_the_wait_never_tells(client, owner):
    wrong_emails(client, 5)

    for_the_owner = client.post(STEP_1, {"who": OWNER_EMAIL})
    for_a_stranger = client.post(STEP_1, {"who": "nobody@example.com"})

    assert for_the_owner.status_code == 200
    assert "Too many wrong emails on this device." in page(for_the_owner)
    assert the_answer(for_the_owner, OWNER_EMAIL) == the_answer(
        for_a_stranger, "nobody@example.com"
    )
    assert len(mail.outbox) == 0


@pytest.mark.django_db
def test_sign_67_a_device_code_still_signs_in_while_emails_wait(client, owner, floor):
    wrong_emails(client, 5)

    client.post(STEP_1, {"who": device_code_for(floor, owner)})

    assert signed_in(client)


@pytest.mark.django_db
def test_sign_67_the_wait_ends_15_minutes_after_the_first_of_the_5(client, owner):
    now = timezone.now()
    first = now - timedelta(minutes=14)
    keep_wrong_emails(client, [first, *(now - timedelta(minutes=m) for m in (10, 5, 2, 1))])

    html = page(client.post(STEP_1, {"who": OWNER_EMAIL}))

    ends = clock(first + timedelta(minutes=15))
    assert f"Too many wrong emails on this device. Try again after {ends}." in html
    # A minute later the first of the 5 has left the 15 minutes, so the wait is over.
    a_minute_passes_for_wrong_emails(client)
    assert client.post(STEP_1, {"who": OWNER_EMAIL}).url == CODE_STEP


@pytest.mark.django_db
def test_sign_67_a_try_during_the_wait_is_not_counted_so_its_end_never_moves(client, owner):
    now = timezone.now()
    keep_wrong_emails(client, [now - timedelta(minutes=m) for m in (14, 13, 12, 11, 10)])

    client.post(STEP_1, {"who": "nobody@example.com"})

    # The time already shown still holds (SIGN-68): a minute later the first of the 5 has
    # left the 15 minutes, and an owner's email goes on.
    assert len(kept_wrong_emails(client)) == 5
    a_minute_passes_for_wrong_emails(client)
    assert client.post(STEP_1, {"who": OWNER_EMAIL}).url == CODE_STEP


def waiting_on_a_code_step(client):
    """4 wrong emails, the owner's email, whose code step opens, then Change and a fifth
    wrong email: this browser waits, and still holds the owner's code step (SIGN-67)."""
    wrong_emails(client, 4)
    client.post(STEP_1, {"who": OWNER_EMAIL})
    client.post(STEP_1, {"who": "nobody4@example.com"})


@pytest.mark.django_db
def test_sign_67_the_wait_never_takes_away_the_code_step_of_an_owners_email(client, owner):
    waiting_on_a_code_step(client)
    code = code_in_last_email()

    response = client.post(STEP_1, {"who": OWNER_EMAIL}, follow=True)

    # This browser was already told the email is an owner's, so the wait hides nothing
    # here: SIGN-20 answers, and the code it holds still signs in.
    assert response.redirect_chain[-1][0] == CODE_STEP
    assert "A code was sent to this email a moment ago." in page(response)
    client.post(CODE_STEP, {"code": code})
    assert signed_in(client)


@pytest.mark.django_db
def test_sign_67_send_a_new_code_still_sends_while_this_browser_waits(client, owner):
    waiting_on_a_code_step(client)
    a_minute_later()

    html = page(client.post(STEP_1, {"who": OWNER_EMAIL}, follow=True))

    assert f"We sent a new code to <strong>{OWNER_EMAIL}</strong>" in html
    assert len(mail.outbox) == 2


@pytest.mark.django_db
def test_sign_67_after_its_code_step_closes_the_email_still_goes_on_at_the_time_given(
    client, owner
):
    waiting_on_a_code_step(client)
    a_minute_later()
    # The owner asks on another device, which ends the code this browser holds (SIGN-19).
    send_sign_in_code(owner)
    refused = client.post(STEP_1, {"who": OWNER_EMAIL})
    assert "A code was sent to this email a moment ago." in page(refused)
    assert client.get(CODE_STEP).url == STEP_1

    a_minute_later()
    response = client.post(STEP_1, {"who": OWNER_EMAIL})

    # At the time the page gave, the email goes on, though this browser still waits.
    assert response.url == CODE_STEP
    assert len(mail.outbox) == 3


@pytest.mark.django_db
def test_sign_67_continue_after_the_fifth_wrong_code_still_sends_while_this_browser_waits(
    client, owner
):
    waiting_on_a_code_step(client)
    right = code_in_last_email()
    wrong = "000000" if right != "000000" else "111111"
    a_minute_later()
    for _ in range(4):
        client.post(CODE_STEP, {"code": wrong})
    fifth = client.post(CODE_STEP, {"code": wrong}, follow=True)
    assert "That code no longer works. Press Continue to get a new one." in page(fifth)

    response = client.post(STEP_1, {"who": OWNER_EMAIL})

    assert response.url == CODE_STEP
    assert len(mail.outbox) == 2


@pytest.mark.django_db
def test_sign_67_an_owners_email_told_on_its_first_ask_still_goes_on_while_this_browser_waits(
    client, owner
):
    wrong_emails(client, 4)
    # The owner asked on another device a moment ago, so the first ask here is refused.
    send_sign_in_code(owner)
    refused = client.post(STEP_1, {"who": OWNER_EMAIL})
    assert "A code was sent to this email a moment ago." in page(refused)
    client.post(STEP_1, {"who": "nobody4@example.com"})
    a_minute_later()

    response = client.post(STEP_1, {"who": OWNER_EMAIL})

    assert response.url == CODE_STEP
    assert len(mail.outbox) == 2


@pytest.mark.django_db
def test_sign_67_two_owners_on_one_browser_both_still_go_on_while_it_waits(client, workshop, owner):
    other = MembershipFactory(owner=True, workshop=workshop).user
    wrong_emails(client, 4)
    client.post(STEP_1, {"who": OWNER_EMAIL})
    # The second owner's code step takes the place of the first one's.
    client.post(STEP_1, {"who": other.email})
    assert "Too many wrong emails on this device." in page(
        client.post(STEP_1, {"who": "nobody4@example.com"})
    )
    a_minute_later()

    first = client.post(STEP_1, {"who": OWNER_EMAIL})
    # Now the first owner's code step takes the place of the second one's.
    second = client.post(STEP_1, {"who": other.email})

    assert first.url == CODE_STEP
    assert second.url == CODE_STEP
    assert len(mail.outbox) == 4


@pytest.mark.django_db
def test_sign_67_an_owners_email_told_while_the_mail_was_down_still_goes_on_while_it_waits(
    client, owner, settings
):
    working = settings.MAILERS
    wrong_emails(client, 4)
    settings.MAILERS = BROKEN_MAILER
    down = client.post(STEP_1, {"who": OWNER_EMAIL})
    assert "The email did not go out, so no code was sent." in page(down)
    assert "Too many wrong emails on this device." in page(
        client.post(STEP_1, {"who": "nobody4@example.com"})
    )
    settings.MAILERS = working

    response = client.post(STEP_1, {"who": OWNER_EMAIL})

    assert response.url == CODE_STEP
    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_sign_67_the_email_it_was_told_about_still_goes_on_in_other_capitals(client, owner):
    wrong_emails(client, 4)
    client.post(STEP_1, {"who": "Ravi@Example.com"})
    client.post(STEP_1, {"who": "nobody4@example.com"})
    a_minute_later()

    response = client.post(STEP_1, {"who": "RAVI@EXAMPLE.COM"})

    assert response.url == CODE_STEP
    assert len(mail.outbox) == 2


@pytest.mark.django_db
def test_sign_67_while_it_waits_only_the_emails_it_was_told_about_are_looked_up(
    client, workshop, owner
):
    other = MembershipFactory(owner=True, workshop=workshop).user
    waiting_on_a_code_step(client)

    response = client.post(STEP_1, {"who": other.email})

    assert "Too many wrong emails on this device." in page(response)
    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_sign_67_an_owners_email_never_counts_as_wrong(client, owner):
    # One code, then five refusals of SIGN-20.
    for _ in range(6):
        client.post(STEP_1, {"who": OWNER_EMAIL})

    assert NO_OWNER in page(client.post(STEP_1, {"who": "nobody@example.com"}))


@pytest.mark.django_db
def test_sign_67_it_counts_this_browser_only(client):
    wrong_emails(client, 5)
    client.cookies.clear()

    assert NO_OWNER in page(client.post(STEP_1, {"who": "nobody@example.com"}))


@pytest.mark.django_db
def test_sign_20_send_a_new_code_too_soon_says_until_when_and_the_code_still_works(client, owner):
    client.post(STEP_1, {"who": OWNER_EMAIL})
    code = code_in_last_email()

    response = client.post(STEP_1, {"who": OWNER_EMAIL}, follow=True)

    ends = clock(SignInCode.objects.get().created_at + timedelta(minutes=1))
    words = f"A code was sent to this email a moment ago. You can ask for another after {ends}."
    assert response.redirect_chain[-1][0] == CODE_STEP
    assert words in page(response)
    assert len(mail.outbox) == 1
    client.post(CODE_STEP, {"code": code})
    assert signed_in(client)


@pytest.mark.django_db
def test_sign_20_on_another_device_the_email_step_says_the_limit_with_the_email_kept(client, owner):
    for _ in range(3):
        record = send_sign_in_code(owner)
        SignInCode.objects.filter(pk=record.pk).update(
            created_at=F("created_at") - timedelta(minutes=20)
        )

    response = client.post(STEP_1, {"who": OWNER_EMAIL})

    oldest = SignInCode.objects.order_by("created_at").first().created_at
    words = (
        "3 codes were sent to this email in the last hour. "
        f"You can ask for another after {clock(oldest + timedelta(hours=1))}."
    )
    html = page(response)
    assert response.status_code == 200
    assert words in html
    assert f'value="{OWNER_EMAIL}"' in html
    assert len(mail.outbox) == 3


@pytest.mark.django_db
def test_sign_20_a_held_code_that_no_longer_works_leaves_the_email_step(client, owner):
    client.post(STEP_1, {"who": OWNER_EMAIL})
    SignInCode.objects.update(ends_at=timezone.now())

    response = client.post(STEP_1, {"who": OWNER_EMAIL})

    assert response.status_code == 200
    assert "A code was sent to this email a moment ago." in page(response)
    # Its code step closes, so Back never shows it again for a code that cannot work.
    assert client.get(CODE_STEP).url == STEP_1


@pytest.mark.django_db
def test_sign_20_send_a_new_code_says_when_it_works_again(client, owner):
    html = page(client.post(STEP_1, {"who": OWNER_EMAIL}, follow=True))

    ends = clock(SignInCode.objects.get().created_at + timedelta(minutes=1))
    assert f"Send a new code after {ends}" in html

    a_minute_later()
    html = page(client.get(CODE_STEP))
    assert "Send a new code after" not in html
    assert "Send a new code" in html


@pytest.mark.django_db
def test_sign_20_counts_each_account_so_two_owners_on_one_device_each_get_a_code(
    client, workshop, owner
):
    other = MembershipFactory(owner=True, workshop=workshop).user

    client.post(STEP_1, {"who": OWNER_EMAIL})
    response = client.post(STEP_1, {"who": other.email}, follow=True)

    assert response.redirect_chain[-1][0] == CODE_STEP
    # The first code for this email, not Send a new code (SIGN-15).
    assert f"We sent a code to <strong>{other.email}</strong>" in page(response)
    assert len(mail.outbox) == 2


@pytest.mark.django_db
def test_sign_20_another_owners_limit_never_opens_the_code_step_this_browser_holds(
    client, workshop, owner
):
    other = MembershipFactory(owner=True, workshop=workshop).user
    send_sign_in_code(other)
    client.post(STEP_1, {"who": OWNER_EMAIL})

    response = client.post(STEP_1, {"who": other.email})

    html = page(response)
    assert response.status_code == 200
    assert "A code was sent to this email a moment ago." in html
    assert f'value="{other.email}"' in html


@pytest.mark.django_db
def test_sign_10_an_email_in_any_capitals_and_spaces_goes_on_to_the_code_step(client, owner):
    response = client.post(STEP_1, {"who": " Ravi@EXAMPLE.com "})

    assert response.url == CODE_STEP
    assert mail.outbox[0].to == [OWNER_EMAIL]


@pytest.mark.django_db
def test_sign_10_send_a_new_code_in_other_capitals_is_the_same_email(client, owner):
    client.post(STEP_1, {"who": "Ravi@EXAMPLE.com"})

    response = client.post(STEP_1, {"who": "ravi@example.COM"}, follow=True)

    assert response.redirect_chain[-1][0] == CODE_STEP
    a_minute_later()
    html = page(client.post(STEP_1, {"who": "RAVI@example.com"}, follow=True))
    assert "We sent a new code to" in html


@pytest.mark.django_db
def test_sign_22_a_wrong_code_says_how_many_tries_are_left(client, owner):
    client.post(STEP_1, {"who": OWNER_EMAIL})

    assert "Wrong code. 4 tries left." in page(client.post(CODE_STEP, {"code": "000000"}))


@pytest.mark.django_db
def test_sign_22_the_fifth_wrong_code_goes_back_to_step_1_with_the_email_kept(client, owner):
    client.post(STEP_1, {"who": OWNER_EMAIL})
    right = code_in_last_email()
    wrong = "000000" if right != "000000" else "111111"
    a_minute_later()
    for _ in range(4):
        client.post(CODE_STEP, {"code": wrong})

    response = client.post(CODE_STEP, {"code": wrong}, follow=True)

    html = page(response)
    assert response.redirect_chain[-1][0] == STEP_1
    assert "That code no longer works. Press Continue to get a new one." in html
    assert f'value="{OWNER_EMAIL}"' in html


@pytest.mark.django_db
def test_sign_20_a_code_that_no_longer_works_says_when_another_can_be_asked_for(client, owner):
    client.post(STEP_1, {"who": OWNER_EMAIL})
    right = code_in_last_email()
    wrong = "000000" if right != "000000" else "111111"
    for _ in range(4):
        client.post(CODE_STEP, {"code": wrong})

    # The fifth wrong code, inside the minute after the code was sent.
    response = client.post(CODE_STEP, {"code": wrong}, follow=True)

    html = page(response)
    ends = clock(SignInCode.objects.get().created_at + timedelta(minutes=1))
    assert response.redirect_chain[-1][0] == STEP_1
    assert (
        "That code no longer works. A code was sent to this email a moment ago. "
        f"You can ask for another after {ends}."
    ) in html
    assert "Press Continue" not in html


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

    response = client.post(STEP_1, {"who": OWNER_EMAIL})

    html = page(response)
    assert response.status_code == 200
    assert "The email did not go out, so no code was sent." in html
    assert f'value="{OWNER_EMAIL}"' in html
    # It spent no limit: the next try is not told to wait.
    assert "a moment ago" not in page(client.post(STEP_1, {"who": OWNER_EMAIL}))


@pytest.mark.django_db
def test_sign_25_when_a_new_code_cannot_go_out_the_code_held_still_works(client, owner, settings):
    client.post(STEP_1, {"who": OWNER_EMAIL})
    code = code_in_last_email()
    a_minute_later()
    settings.MAILERS = BROKEN_MAILER

    response = client.post(STEP_1, {"who": OWNER_EMAIL}, follow=True)

    # The code step stays, so the code already emailed, or one read out by phone
    # (SIGN-28), can still be typed.
    assert response.redirect_chain[-1][0] == CODE_STEP
    assert "The email did not go out, so no code was sent." in page(response)
    client.post(CODE_STEP, {"code": code})
    assert signed_in(client)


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


@pytest.mark.django_db
@pytest.mark.parametrize(
    "asked",
    [
        pytest.param("/" + "x" * 500, id="too long to keep"),
        pytest.param("x", id="no path of this site, which no page is named by"),
        pytest.param("https://another.example/", id="another site"),
        pytest.param("//another.example/", id="another site, with no scheme"),
    ],
)
def test_sign_13_a_page_that_cannot_be_opened_is_never_kept(client, owner, asked):
    """It waits in the session, which anyone may start, so it has a longest length."""
    assert 'name="next" value=""' in page(client.get(STEP_1, {"next": asked}))

    client.post(STEP_1, {"who": OWNER_EMAIL, "next": asked})
    assert client.session[views.PENDING]["next"] == ""
    assert client.post(CODE_STEP, {"code": code_in_last_email()}).url == HOME


@pytest.mark.django_db
def test_sign_13_a_page_that_cannot_be_kept_opens_the_home_page_never_an_older_one(client, owner):
    wrong_codes(client, 4)
    client.post(STEP_1, {"who": "BCDF-BCDF", "next": "/stock/"})
    assert client.session[views.PENDING]["next"] == "/stock/"

    assert 'name="next" value=""' in page(client.get(STEP_1, {"next": "/" + "x" * 500}))


@pytest.mark.django_db
def test_sign_13_the_longest_page_kept_is_opened(client, owner):
    asked = "/paid-bills/?search=" + "k" * (NEXT_MAX_LENGTH - 20)
    assert len(asked) == NEXT_MAX_LENGTH

    client.post(STEP_1, {"who": OWNER_EMAIL, "next": asked})

    assert client.post(CODE_STEP, {"code": code_in_last_email()}).url == asked
