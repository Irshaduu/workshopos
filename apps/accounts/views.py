"""Pages of accounts: thin, from the request to a form, a service and the answer (ADR-0005).

Signing in is one page in steps (ADR-0025, ADR-0027, ADR-0034). Its one box takes
an email or a device code: an owner's email goes on to the code step, any other
email is told so, and a device code signs the device in there and then. Each step
has its own address, and a form that went through answers with a redirect, so
Back or refresh never sends it again.

Logins and devices is the owners' page of the workshop's devices: each owner's, then
each role's that signs in with a device code, with New code on a role and Remove on a
device (ADR-0027, ADR-0041).
"""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_not_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import formats, timezone
from django.utils.dateparse import parse_datetime
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_GET, require_http_methods

from apps.accounts import services
from apps.accounts.decorators import page, workshop_not_required
from apps.accounts.forms import CodeForm, NewCodeForm, WhoForm
from apps.accounts.selectors import (
    CODES_PER_HOUR,
    SHOWN_NAME_LENGTH,
    WRONG_CODE_TIME,
    WRONG_CODES_ON_A_BROWSER,
    WRONG_EMAIL_TIME,
    WRONG_EMAILS_ON_A_BROWSER,
    code_tries_left,
    device_codes_paused_until,
    device_of,
    devices_signed_in_with,
    logins_with_devices,
    new_code_wait,
    next_page,
    owner_by_email,
    shown_code,
    shown_until,
    wait_ends_at,
)
from apps.accounts.services import (
    CodeNotSent,
    CodeNotYet,
    count_wrong_device_code,
    send_sign_in_code,
)
from apps.accounts.sessions import DEVICE

# What the browser's session keeps between the steps, under one key that is
# removed at sign-in: what was typed ("who"), the step it reached, the page
# first asked for ("next"), and on the code step the code's id ("code") and
# whether Send a new code made it ("new").
PENDING = "sign_in"

# When this browser typed an email that is not an owner's, in the last 15 minutes
# (SIGN-67).
WRONG_EMAILS = "sign_in_wrong_emails"

# When this browser typed a wrong device code, in the last 15 minutes (SIGN-56).
WRONG_DEVICE_CODES = "sign_in_wrong_device_codes"

# The emails this browser was told are an owner's, in small letters. While it waits
# after wrong emails, these are still looked up, because the wait hides nothing there
# (SIGN-67). Only an owner's email is ever kept here, so the list stays short.
KNOWN_OWNER_EMAILS = "sign_in_known_owner_emails"


@page("sign_in")
@login_not_required  # The first step of signing in: nobody is signed in yet.
@never_cache
# The box may hold a device code, which never reaches an error report (SIGN-60).
@sensitive_post_parameters("who")
@require_http_methods(["GET", "POST"])
def sign_in(request):
    """Step 1, for every role (SIGN-1): an owner's email goes on to the code step, any
    other email is told so (SIGN-15), and anything else is a device code, which signs
    this device in (SIGN-2)."""
    if request.user.is_authenticated:
        return redirect("jobs:live_board")
    pending = request.session.get(PENDING, {})
    if request.method == "POST":
        form = WhoForm(request.POST)
        next_url = next_page(request, request.POST.get("next", ""))
        if form.is_valid():
            if form.is_email():
                answer = _with_email(request, form, next_url)
            else:
                answer = _with_device_code(request, form, next_url)
            if answer is not None:
                return answer
    else:
        # A device code is never kept, so only an owner's email comes back here.
        form = WhoForm(initial={"who": pending.get("who", "")})
        next_url = (
            next_page(request, request.GET["next"])
            if "next" in request.GET
            else pending.get("next", "")
        )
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
    if pending.get("step") != "code" or not pending.get("code"):
        return redirect("accounts:sign_in")  # SIGN-26
    form = CodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        code = form.cleaned_data["code"]
        owner = authenticate(request, sign_in_code_id=pending["code"], code_secret=code)
        if owner is not None:
            return _signed_in(request, owner, pending["next"])
        left = code_tries_left(pending["code"])
        if not left:
            # Used, too old, or guessed wrong 5 times: back to step 1, with
            # the email kept (SIGN-16, SIGN-22). When no new code can go out
            # yet, the page says when one can, never Press Continue (SIGN-20).
            wait = new_code_wait(pending["code"])
            request.session[PENDING] = {"who": pending["who"], "next": pending["next"]}
            if wait:
                messages.error(
                    request,
                    _("That code no longer works. %(wait)s") % {"wait": _code_wait_words(wait)},
                )
            else:
                messages.error(
                    request, _("That code no longer works. Press Continue to get a new one.")
                )
            return redirect("accounts:sign_in")
        form.add_error(
            "code",
            ngettext("Wrong code. %(left)d try left.", "Wrong code. %(left)d tries left.", left)
            % {"left": left},
        )
    # Send a new code says when it works again (SIGN-20).
    wait = new_code_wait(pending["code"])
    context = {
        "form": form,
        "email": pending["who"],
        "new_code": pending.get("new", False),
        "new_code_after": shown_until(wait.until) if wait else None,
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
    """Logins and devices: every signed-in device of the workshop, under its owner or its
    role (SIGN-62). New code's link names its role in the address, and the page then comes
    with that role's card open, so New code works with no script too."""
    return _logins_page(request, asked=request.GET.get("new-code"))


@page("staff_logins_and_devices", "accounts.link_device")
@require_http_methods(["GET", "POST"])
@sensitive_variables()
def link_device(request, key):
    """New code: it asks who the code is for, makes that name's new login of the card's
    role, and shows its device code once, in this answer only, never in a redirect or a
    page that can show it again (SIGN-50, SIGN-54, SIGN-69, SIGN-70). A name that may not
    be used comes back in its card, with why. A GET goes to the page, so a session that
    ended while someone pressed Make code comes back to a real page (SIGN-38)."""
    if request.method == "GET":
        return redirect("accounts:logins_and_devices")
    form = NewCodeForm(request.POST)
    if "role" in form.errors:
        # The page sends the card's own role. Only a send made by hand has none, or one
        # that signs in by email, like Owner.
        raise Http404
    role = form.cleaned_data["role"]
    if form.is_valid():
        try:
            code, record = services.link_device(
                request.workshop, role, form.cleaned_data["name"], key, by=request.user
            )
        except ValidationError as refused:
            form.add_error("name", refused.messages)
        else:
            return _code_made(request, code, record)
    return _logins_page(request, refused=(role, form))


def _code_made(request, code, record):
    """New code's answer: the code alone, shown once (SIGN-54)."""
    name = record.user.shown_name()
    if code is None:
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
def _logins_page(request, new_code=None, refused=None, asked=None):
    """The page, or a new code alone. A refused New code comes back as `refused`, its
    role and its form: that role's card is sent open, with why and what was typed. `asked`
    is the role whose New code link was followed: its card is sent open too."""
    cards = logins_with_devices(request.workshop, this_session_key=request.session.session_key)
    refused_role, refused_form = refused or (None, None)
    context = {
        # Each card with the form of its New code card, the refused one or an empty one,
        # and whether that card is sent open. An owner's card shows no New code.
        "cards": [
            (
                card,
                refused_form if card.is_of(refused_role) else NewCodeForm(),
                card.is_of(refused_role) or card.is_of(asked),
            )
            for card in cards
        ],
        "new_code": new_code,
        "address": request.get_host(),
        "name_length": SHOWN_NAME_LENGTH,
    }
    return render(request, "accounts/logins_and_devices.html", context)


def _with_email(request, form, next_url):
    """An email: an owner's goes on to the code step, and any other is told so (SIGN-15).
    None when the email step shows again, with the email in its box."""
    email = form.cleaned_data["who"]
    wait = _wrong_email_wait(request)
    if wait and not _is_known_owner_email(request, email):
        # No email is looked up while this browser waits, an owner's too, so the wait
        # itself never tells. An email this browser was already told is an owner's is
        # still looked up: the wait hides nothing there, and Send a new code or Continue
        # works at the time the page gave (SIGN-67, SIGN-68).
        messages.warning(request, wait)
        return None
    owner = owner_by_email(email)
    if owner is not None:
        # Whatever the answer, it tells this browser the email is an owner's (SIGN-15).
        _keep_known_owner_email(request, email)
        return _ask_for_code(request, owner, email, next_url, _is_send_a_new_code(request, email))
    if not wait:
        # Counted only outside a wait, so a try during it never moves the time already
        # shown (SIGN-67, SIGN-68).
        _keep_times(request, WRONG_EMAILS, [*_wrong_emails(request), timezone.now()])
        wait = _wrong_email_wait(request)
    if wait:
        # The fifth wrong email starts the wait: it is said at once, before another
        # email is tried.
        messages.warning(request, wait)
    else:
        form.add_error("who", _("No owner signs in with this email. Check it, or try another one."))
    return None


def _is_known_owner_email(request, email):
    """Whether this browser was already told that this email is an owner's, in any
    capitals (SIGN-10, SIGN-67)."""
    return email.lower() in request.session.get(KNOWN_OWNER_EMAILS, [])


def _keep_known_owner_email(request, email):
    """Keeps that this browser was told this email is an owner's (SIGN-67)."""
    known = request.session.get(KNOWN_OWNER_EMAILS, [])
    if email.lower() not in known:
        request.session[KNOWN_OWNER_EMAILS] = [*known, email.lower()]


def _is_send_a_new_code(request, email):
    """Whether this email is the one of the code step this browser is on, in any capitals:
    then asking for it is Send a new code (SIGN-10, SIGN-20)."""
    pending = request.session.get(PENDING, {})
    return pending.get("step") == "code" and pending["who"].lower() == email.lower()


def _ask_for_code(request, owner, email, next_url, again):
    """Sends this owner a code, unless the account may not get one yet (SIGN-20) or the
    email does not go out (SIGN-25). `again` is Send a new code. None when the email step
    shows again, with the email in its box."""
    pending = request.session.get(PENDING, {})
    try:
        record = send_sign_in_code(owner)
    except CodeNotYet as refused:
        # No code is sent, and the page says which limit holds, and until when.
        messages.warning(request, _code_wait_words(refused.wait))
        return _not_sent(request, pending, email, next_url, again)
    except CodeNotSent:
        # Said plainly, and this try counts towards no limit (SIGN-25).
        messages.error(
            request,
            _(
                "The email did not go out, so no code was sent. Try again in a moment. "
                "If it keeps happening, tell your developer."
            ),
        )
        return _not_sent(request, pending, email, next_url, again)
    request.session[PENDING] = {
        "who": email,
        "step": "code",
        "next": next_url,
        "code": str(record.pk),
        # The code step then says a new code was sent (SIGN-15).
        "new": again,
    }
    return redirect("accounts:sign_in_code")


def _not_sent(request, pending, email, next_url, again):
    """After an ask that sent no code: when this browser holds a code for this email that
    still works, the code step stays, so that code can still be typed (SIGN-20, SIGN-25).
    Otherwise None: the email step shows again, with the email in its box."""
    if again and code_tries_left(pending["code"]):
        request.session[PENDING] = {**pending, "next": next_url}
        return redirect("accounts:sign_in_code")
    if again:
        # The code it holds no longer works, so its step closes, as after the fifth wrong
        # code (SIGN-22, SIGN-26).
        request.session[PENDING] = {"who": email, "next": next_url}
    return None


def _code_wait_words(wait):
    """What the page says when the account may not get a new code yet (SIGN-20)."""
    time = _clock(wait.until)
    if wait.per_hour:
        return ngettext(
            "%(count)d code was sent to this email in the last hour. "
            "You can ask for another after %(time)s.",
            "%(count)d codes were sent to this email in the last hour. "
            "You can ask for another after %(time)s.",
            CODES_PER_HOUR,
        ) % {"count": CODES_PER_HOUR, "time": time}
    return _(
        "A code was sent to this email a moment ago. You can ask for another after %(time)s."
    ) % {"time": time}


def _wrong_emails(request):
    """When this browser typed an email that is not an owner's, in the last 15 minutes
    (SIGN-67)."""
    return _times(request, WRONG_EMAILS, WRONG_EMAIL_TIME)


def _wrong_email_wait(request):
    """What to say while this browser may not try an email; None when it may (SIGN-67).

    5 wrong emails in 15 minutes make it wait. It counts this browser only.
    """
    until = wait_ends_at(_wrong_emails(request), WRONG_EMAILS_ON_A_BROWSER, WRONG_EMAIL_TIME)
    if until is None:
        return None
    return _("Too many wrong emails on this device. Try again after %(time)s.") % {
        "time": _clock(until)
    }


def _clock(moment):
    """A wait's end in the Time style, like 2:43 PM (docs/DESIGN.md, SIGN-68)."""
    return formats.time_format(shown_until(moment))


def _times(request, key, within):
    """The times this browser keeps under this key, from the last `within`, oldest first."""
    now = timezone.now()
    times = [parse_datetime(value) for value in request.session.get(key, [])]
    return sorted(time for time in times if time and now - time < within)


def _keep_times(request, key, times):
    request.session[key] = [time.isoformat() for time in times]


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
    """The sign-in page again, with the wait above the box. The box never shows the device
    code typed (SIGN-60), only an owner's email typed before. Nothing is checked, and an
    owner's email still goes on to the emailed code (SIGN-56, SIGN-57)."""
    request.session[PENDING] = {**request.session.get(PENDING, {}), "next": next_url}
    messages.warning(request, words)
    return redirect("accounts:sign_in")


def _device_code_wait(request):
    """What to say when no device code may be checked now; None when one may.

    This browser waits after 5 wrong codes in 15 minutes (SIGN-56). The whole server
    takes none while 20 wrong ones came in the last 15 minutes, and says so in the
    same words to everyone, so it tells nothing about any login (SIGN-57).
    """
    until = wait_ends_at(_wrong_device_codes(request), WRONG_CODES_ON_A_BROWSER, WRONG_CODE_TIME)
    if until is not None:
        return _("Too many wrong codes on this device. Try again after %(time)s.") % {
            "time": _clock(until)
        }
    until = device_codes_paused_until()
    if until is not None:
        return _("Device codes are paused after many wrong tries. Try again after %(time)s.") % {
            "time": _clock(until)
        }
    return None


def _signed_in(request, account, next_url):
    """Signs the account in on this device, then opens the page first asked for, if it
    is on this site; otherwise the home page (SIGN-13).

    The one way our sign-in steps sign a device in. It keeps how the device got in,
    which the session's store copies to the device's row at every save, for the
    owners' list (SIGN-62): the code it signed in with, and its system and browser.
    """
    for key in (PENDING, WRONG_EMAILS, WRONG_DEVICE_CODES, KNOWN_OWNER_EMAILS):
        request.session.pop(key, None)
    login(request, account)
    code = getattr(account, "sign_in_code", None)
    system, browser = device_of(request.headers.get("User-Agent", ""))
    request.session[DEVICE] = {
        "code": str(code.pk) if code else None,
        "system": system.value,
        "browser": browser.value,
    }
    return redirect(next_page(request, next_url) or "jobs:live_board")
