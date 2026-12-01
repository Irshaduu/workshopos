"""Pages of accounts: thin, from the request to a form, a service and the answer (ADR-0005).

Signing in is one page in steps (ADR-0025, ADR-0027). Its one box takes an email
or a device code: an email goes on to the owner's code step, and a device code
signs the device in there and then. Each step has its own address, and a form
that went through answers with a redirect, so Back or refresh never sends it
again.

Logins and devices is the owners' page of the workshop's logins, each with its
devices: New code on a login, and Remove on a device (ADR-0027).
"""

import math
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_not_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_GET, require_http_methods

from apps.accounts import services
from apps.accounts.decorators import page, workshop_not_required
from apps.accounts.forms import CodeForm, WhoForm
from apps.accounts.selectors import (
    CODE_GAP,
    CODE_TIME,
    CODES_PER_HOUR,
    WRONG_CODE_TIME,
    WRONG_CODES,
    WRONG_CODES_ON_A_BROWSER,
    code_tries_left,
    device_codes_paused,
    device_of,
    devices_signed_in_with,
    login_for_a_code,
    logins_with_devices,
    minutes_to_wait,
    on_this_site,
    shown_code,
)
from apps.accounts.services import CodeNotSent, count_wrong_device_code, send_sign_in_code
from apps.accounts.sessions import DEVICE

# What the browser's session keeps between the steps, under one key that is
# removed at sign-in: what was typed ("who"), the step it reached, the page
# first asked for ("next"), and on the code step the code's id ("code"),
# when it was asked for ("asked_at"), and the wrong tries of an email with
# no code behind it ("wrong").
PENDING = "sign_in"

# This browser's code requests in the last hour (SIGN-21), kept apart, so a
# new email typed in step 1 does not wipe them.
ASKED = "sign_in_codes_asked"

# When this browser typed a wrong device code, in the last 15 minutes (SIGN-56).
WRONG_DEVICE_CODES = "sign_in_wrong_device_codes"


@page("sign_in")
@login_not_required  # The first step of signing in: nobody is signed in yet.
@never_cache
# The box may hold a device code, which never reaches an error report (SIGN-60).
@sensitive_post_parameters("who")
@require_http_methods(["GET", "POST"])
def sign_in(request):
    """Step 1, for every role (SIGN-1): an email goes on to an owner's code, and anything
    else is a device code, which signs this device in (SIGN-2)."""
    if request.user.is_authenticated:
        return redirect("jobs:live_board")
    pending = request.session.get(PENDING, {})
    if request.method == "POST":
        form = WhoForm(request.POST)
        next_url = request.POST.get("next", "")
        if form.is_valid():
            if form.is_email():
                return _ask_for_code(request, form.cleaned_data["who"], next_url)
            answer = _with_device_code(request, form, next_url)
            if answer is not None:
                return answer
    else:
        # A device code is never kept, so only an owner's email comes back here.
        form = WhoForm(initial={"who": pending.get("who", "")})
        next_url = request.GET.get("next") or pending.get("next", "")
    return render(request, "accounts/sign_in.html", {"form": form, "next": next_url})


@page("sign_in")
@login_not_required  # A step of signing in: nobody is signed in yet.
@never_cache
@sensitive_post_parameters("code")
@require_http_methods(["GET", "POST"])
@sensitive_variables()
def sign_in_code(request):
    """Step 2 for an owner: the 6-digit code from the email (SIGN-3, SIGN-22, SIGN-23)."""
    if request.user.is_authenticated:
        return redirect("jobs:live_board")
    pending = request.session.get(PENDING, {})
    if pending.get("step") != "code":
        return redirect("accounts:sign_in")  # SIGN-26
    form = CodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        code = form.cleaned_data["code"]
        if pending["code"]:
            owner = authenticate(request, sign_in_code_id=pending["code"], code_secret=code)
            if owner is not None:
                return _signed_in(request, owner, pending["next"])
            left = code_tries_left(pending["code"])
        else:
            # No code went out for this email. It is answered as a real code
            # would be, so this step never tells who has an account (SIGN-15).
            pending["wrong"] += 1
            request.session[PENDING] = pending
            left = _tries_left_without_a_code(pending)
        if not left:
            # Used, too old, or guessed wrong 5 times: back to step 1, with
            # the email kept (SIGN-16, SIGN-22).
            request.session[PENDING] = {"who": pending["who"], "next": pending["next"]}
            messages.error(
                request, _("That code no longer works. Press Continue to get a new one.")
            )
            return redirect("accounts:sign_in")
        form.add_error(
            "code",
            ngettext("Wrong code. %(left)d try left.", "Wrong code. %(left)d tries left.", left)
            % {"left": left},
        )
    context = {
        "form": form,
        "email": pending["who"],
        "next": pending["next"],
    }
    return render(request, "accounts/sign_in_code.html", context)


@page("sign_in")
@workshop_not_required  # Signing out works even when the workshop is suspended (SIGN-42).
@require_http_methods(["GET", "POST"])
def sign_out(request):
    """Signing out takes two taps: Sign out opens this card, and only the card's
    own Sign out button, a POST, signs out (SIGN-40, SIGN-41). Then the
    sign-in page shows (SIGN-43).

    A member whose role may not sign out, like Floor, is refused: nobody on the
    floor could sign back in alone (SIGN-65). Asked here, by the same permission as
    the menu's row, so the page and the menu agree (ROLE-12). Platform staff, and an
    account with no workshop, may always sign out.
    """
    if request.membership is not None and not request.user.has_perm("accounts.sign_out"):
        raise PermissionDenied
    if request.method == "POST":
        logout(request)
        return redirect(settings.LOGIN_URL)
    return render(request, "accounts/sign_out.html")


@page("staff_logins_and_devices", "accounts.see_logins")
@require_GET
def logins_and_devices(request):
    """Logins and devices: every login of the workshop, with its devices (SIGN-62)."""
    return _logins_page(request)


@page("staff_logins_and_devices", "accounts.link_device")
@require_http_methods(["GET", "POST"])
@sensitive_variables()
def link_device(request, key, new_key):
    """New code: a device code for one login, shown once, in this answer only, never in
    a redirect or a page that can show it again (SIGN-50, SIGN-54). A GET goes to the
    page, so a session that ended while someone pressed New code comes back to a real
    page (SIGN-38); another workshop's login is never found, even then (ROLE-10)."""
    membership = login_for_a_code(request.workshop, key)
    if membership is None:
        raise Http404
    if request.method == "GET":
        return redirect("accounts:logins_and_devices")
    name = membership.user.shown_name()
    made = services.link_device(membership, new_key, by=request.user)
    if made is None:
        # The same New code again, by a double tap or a refresh: its code was shown in
        # the first answer only, and still works (SIGN-54).
        messages.warning(
            request,
            _(
                "A code for %(login)s was made a moment ago. If you did not see it, press "
                "New code again."
            )
            % {"login": name},
        )
        return redirect("accounts:logins_and_devices")
    code, record = made
    return _logins_page(
        request, new_code={"login": name, "code": shown_code(code), "ends_at": record.ends_at}
    )


@page("staff_logins_and_devices", "accounts.remove_device")
@require_http_methods(["GET", "POST"])
def remove_device(request, key):
    """Remove: the device that signed in with this code is signed out at its next
    request (SIGN-63). A GET goes to the page (SIGN-38); another workshop's device is
    never found, even then (ROLE-10)."""
    if devices_signed_in_with(request.workshop, key) is None:
        raise Http404
    if request.method == "GET":
        return redirect("accounts:logins_and_devices")
    removed = services.remove_device(request.workshop, key)
    if removed is None:
        raise Http404
    if removed:
        login, device = removed
        messages.success(
            request,
            _("Removed: %(login)s, %(device)s. It is signed out at its next tap.")
            % {"login": login, "device": device},
        )
    else:
        # Another owner removed it first, or its session ended.
        messages.info(request, _("That device is already signed out."))
    return redirect("accounts:logins_and_devices")


@sensitive_variables()
def _logins_page(request, new_code=None):
    logins = logins_with_devices(request.workshop, this_session_key=request.session.session_key)
    context = {"logins": logins, "new_code": new_code, "address": request.get_host()}
    return render(request, "accounts/logins_and_devices.html", context)


def _ask_for_code(request, email, next_url):
    """Sends a code, unless this browser asked too often (SIGN-15, SIGN-21, SIGN-25)."""
    pending = request.session.get(PENDING, {})
    # Asked again for the email of the code step this browser is on: Send a new code.
    again = pending.get("step") == "code" and pending["who"].lower() == email.lower()
    wait = _too_often(request)
    if wait:
        # No code is sent. The code step shows when this browser can ask
        # again; for the same email, the code it holds still works.
        request.session[PENDING] = (
            {**pending, "next": next_url} if again else _code_step(email, next_url, None)
        )
        messages.warning(request, wait)
        return redirect("accounts:sign_in_code")
    _log_ask(request)
    try:
        record = send_sign_in_code(email)
    except CodeNotSent:
        # Said plainly, and this try counts towards no limit (SIGN-25).
        _forget_last_ask(request)
        request.session[PENDING] = {"who": email, "next": next_url}
        messages.error(
            request,
            _(
                "The email did not go out, so no code was sent. Try again in a moment. "
                "If it keeps happening, tell your developer."
            ),
        )
        return redirect("accounts:sign_in")
    request.session[PENDING] = _code_step(email, next_url, record)
    if again:
        # The code step looks as it did, so it says the new ask was taken, in the same
        # words whatever was typed; the step itself says a code is on its way, if the
        # email is an owner's. A first code needs no notice (SIGN-15).
        messages.info(
            request, _("You asked for a new code. You can ask for another one once a minute.")
        )
    return redirect("accounts:sign_in_code")


def _code_step(email, next_url, record):
    return {
        "who": email,
        "step": "code",
        "next": next_url,
        "code": str(record.pk) if record else None,
        "asked_at": timezone.now().isoformat(),
        "wrong": 0,
    }


def _tries_left_without_a_code(pending):
    """For an email with no code behind it: the tries a real code would have
    left, and none after the 10 minutes a real code lasts (SIGN-15)."""
    if timezone.now() - parse_datetime(pending["asked_at"]) >= CODE_TIME:
        return 0
    return max(0, WRONG_CODES - pending["wrong"])


def _times(request, key, within):
    """The times this browser keeps under this key, from the last `within`, oldest first."""
    now = timezone.now()
    times = [parse_datetime(value) for value in request.session.get(key, [])]
    return sorted(time for time in times if time and now - time < within)


def _keep_times(request, key, times):
    request.session[key] = [time.isoformat() for time in times]


def _codes_asked(request):
    """This browser's code requests in the last hour, oldest first (SIGN-21)."""
    return _times(request, ASKED, timedelta(hours=1))


def _too_often(request):
    """What to say when this browser asked too often; None when it may ask (SIGN-21).

    It counts this browser only, never the account, so it cannot tell who has
    an account. The account's own limits stay underneath, unseen (SIGN-20).
    """
    asked = _codes_asked(request)
    now = timezone.now()
    if asked and now - asked[-1] < CODE_GAP:
        seconds = math.ceil((asked[-1] + CODE_GAP - now).total_seconds())
        return ngettext(
            "A code was asked for on this device a moment ago. "
            "You can ask for another in %(seconds)d second.",
            "A code was asked for on this device a moment ago. "
            "You can ask for another in %(seconds)d seconds.",
            seconds,
        ) % {"seconds": seconds}
    if len(asked) >= CODES_PER_HOUR:
        minutes = math.ceil((asked[0] + timedelta(hours=1) - now).total_seconds() / 60)
        return ngettext(
            "%(count)d codes were asked for on this device in the last hour. "
            "You can ask for another in %(minutes)d minute.",
            "%(count)d codes were asked for on this device in the last hour. "
            "You can ask for another in %(minutes)d minutes.",
            minutes,
        ) % {"count": len(asked), "minutes": minutes}
    return None


def _log_ask(request):
    _keep_times(request, ASKED, [*_codes_asked(request), timezone.now()])


def _forget_last_ask(request):
    _keep_times(request, ASKED, _codes_asked(request)[:-1])


@sensitive_variables()
def _with_device_code(request, form, next_url):
    """A device code: this device signs in with it, or the page says why not (SIGN-55 to
    SIGN-57, SIGN-61). None when the box shows again, with the one answer."""
    wait = _device_code_wait(request)
    if wait:
        return _waiting(request, wait, next_url)
    code = form.device_code()
    # A code that is not 8 letters from the 20 cannot be one: it counts nothing.
    if code is not None:
        account = authenticate(request, device_code_secret=code)
        if account is not None:
            messages.success(
                request,
                _("This device is now %(login)s. If that is wrong, tell an owner.")
                % {"login": account.shown_name()},
            )
            return _signed_in(request, account, next_url)
        _count_wrong_device_code(request)
        # This wrong code may have started a wait: it is said at once, so nobody
        # asks an owner for a new code that would end before the wait does.
        wait = _device_code_wait(request)
        if wait:
            return _waiting(request, wait, next_url)
    # One answer, whatever the reason, so the page never tells a stranger who signs in
    # here. What was typed stays in the box (SIGN-55).
    form.add_error(
        "who", _("That code does not work. Check the letters, or ask an owner for a new one.")
    )
    return None


def _wrong_device_codes(request):
    """When this browser typed a wrong device code, in the last 15 minutes (SIGN-56)."""
    return _times(request, WRONG_DEVICE_CODES, WRONG_CODE_TIME)


def _count_wrong_device_code(request):
    """One more wrong device code, for this browser and for the whole server."""
    _keep_times(request, WRONG_DEVICE_CODES, [*_wrong_device_codes(request), timezone.now()])
    count_wrong_device_code()


def _waiting(request, words, next_url):
    """The sign-in page again, with the wait above an empty box. Nothing is checked, and
    an owner's email still goes on to the emailed code (SIGN-56, SIGN-57)."""
    request.session[PENDING] = {**request.session.get(PENDING, {}), "next": next_url}
    messages.warning(request, words)
    return redirect("accounts:sign_in")


def _device_code_wait(request):
    """What to say when no device code may be checked now; None when one may.

    This browser waits after 5 wrong codes in 15 minutes (SIGN-56). The whole server
    takes none while 20 wrong ones came in the last 15 minutes, and says so in the
    same words to everyone, so it tells nothing about any login (SIGN-57).
    """
    minutes = minutes_to_wait(_wrong_device_codes(request), WRONG_CODES_ON_A_BROWSER)
    if minutes:
        return ngettext(
            "Too many wrong codes on this device. Try again in %(minutes)d minute.",
            "Too many wrong codes on this device. Try again in %(minutes)d minutes.",
            minutes,
        ) % {"minutes": minutes}
    minutes = device_codes_paused()
    if minutes:
        return ngettext(
            "Device codes are paused after many wrong tries. Try again in %(minutes)d minute.",
            "Device codes are paused after many wrong tries. Try again in %(minutes)d minutes.",
            minutes,
        ) % {"minutes": minutes}
    return None


def _signed_in(request, account, next_url):
    """Signs the account in on this device, then opens the page first asked for, if it
    is on this site; otherwise the home page (SIGN-13).

    The one way our sign-in steps sign a device in. It keeps how the device got in,
    which the session's store copies to the device's row at every save, for the
    owners' list (SIGN-62): the code it signed in with, and its system and browser.
    """
    for key in (PENDING, ASKED, WRONG_DEVICE_CODES):
        request.session.pop(key, None)
    login(request, account)
    code = getattr(account, "sign_in_code", None)
    system, browser = device_of(request.headers.get("User-Agent", ""))
    request.session[DEVICE] = {
        "code": str(code.pk) if code else None,
        "system": system.value,
        "browser": browser.value,
    }
    return redirect(next_url if on_this_site(request, next_url) else "jobs:live_board")
