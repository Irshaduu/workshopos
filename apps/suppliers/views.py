"""Pages of suppliers: thin, from the request to a form, a service and the answer (ADR-0005).

Three pages: the Spare shops list, a shop's page, and Parts in hand. A GET on an address that saves
shows the page it belongs to, with its card open when it has one: so a card works with no script
(docs/DESIGN.md), and a session that ended while someone saved comes back to a real page (SIGN-38).

A part's two cards, its change and its delete, open over the page their pencil or bin is on: its
shop's page as it was left, or Parts in hand. The address names that page, so every answer goes
back to it (SHOP-38). With a script, htmx asks for the card alone and the page stays as it is.
"""

import uuid
from dataclasses import dataclass
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views.decorators.http import require_GET, require_http_methods

from apps.accounts.decorators import page
from apps.audit.selectors import kept_change, kept_delete
from apps.core.forms import PeriodForm, old_form_words
from apps.core.htmx import asks_for_a_part, whole_page_to
from apps.core.pages import PAGE, page_number
from apps.core.text import kept_as_typed
from apps.suppliers import services
from apps.suppliers.forms import (
    AddPartForm,
    ChangePartForm,
    DeletePartForm,
    ShopForm,
    SumForm,
    sum_parts,
)
from apps.suppliers.models import Shop
from apps.suppliers.selectors import (
    SEEN_BY,
    SHOP_FIRST_PERIOD,
    SHOP_PERIODS,
    HistoryAsk,
    SeenBy,
    asked_with,
    history_of,
    money_of,
    parts_in_hand_for,
    saved_part,
    saved_shop,
    shop_of,
    spare_shops_for,
)
from apps.suppliers.services import PartChanged, ShopTurnedOff, StillToPay

#: The name a part's card gives the shop's page it opened over, in its address (SHOP-38). With no
#: such shop, it opened over Parts in hand.
BACK = "back"


# ---------------------------------------------------------------------------------------
# The Spare shops list, and a shop's page
# ---------------------------------------------------------------------------------------


@page("spare_shop_ledgers", "suppliers.see_shops")
@require_GET
def spare_shops(request):
    """The Spare shops list, with a new shop's key in New shop's address (SHOP-6, SHOP-15)."""
    return _list_page(request, uuid.uuid7(), _form(request))


@page("spare_shop_ledgers", "suppliers.save_shop")
@require_http_methods(["GET", "POST"])
def new_shop(request, key):
    """Adds a shop, once, and opens its page (SHOP-6). A refused card opens again with what was
    typed (SHOP-8)."""
    # First, because the form's checks would refuse a repeat as a taken name.
    saved = saved_shop(request.workshop, key)
    if saved is not None:
        return _repeat(request, saved) if request.method == "POST" else _to(saved)
    if request.method == "GET":
        return _list_page(request, key, _form(request), card_open=True)
    form = _form(request, request.POST)
    if form.is_valid():
        try:
            shop = services.add_shop(request.workshop, key, **form.cleaned_data)
        except ValidationError as refused:
            form.add_error("name", refused.messages)
        else:
            return _added(request, shop)
    return _list_page(request, key, form, card_open=True)


@page("spare_shop_ledgers", "suppliers.see_shops")
@require_GET
def shop(request, key):
    """A shop's page, turned on or off (SHOP-12, SHOP-44 to SHOP-46). Its address keeps the
    period, the day its history is seen by, and the page (SHOP-28, SHOP-45)."""
    return _shop_page(request, shop_of(request.workshop, key))


@page("spare_shop_ledgers", "suppliers.save_shop")
@require_http_methods(["GET", "POST"])
def edit_shop(request, key):
    """Changes a shop's name, phone and address: only what this person changed (SHOP-7). A
    refused card opens again with what was typed (SHOP-8)."""
    found = shop_of(request.workshop, key)
    if request.method == "GET":
        return _shop_page(request, found, edit_open=True)
    if not found.is_active:
        return _turned_off_first(request, found)
    form = _form(request, request.POST, shop=found)
    if form.is_valid():
        changes = form.changes()
        if not changes:
            _nothing_changed(request)
            return _to(found)
        try:
            changed = services.change_shop(request.workshop, key, changes=changes)
        except ShopTurnedOff as refused:
            return _turned_off_first(request, refused.shop)
        except ValidationError as refused:
            form.add_error("name", refused.messages)
        else:
            messages.success(request, _("%(name)s updated.") % {"name": changed.name})
            return _to(changed)
    return _shop_page(request, found, form, edit_open=True)


@page("spare_shop_ledgers", "suppliers.save_shop")
@require_http_methods(["GET", "POST"])
def turn_off_shop(request, key):
    """Turns a shop off. It asks no question: Turn on undoes it, on the same page (SHOP-11). While
    anything is to pay, the page says how much instead (SHOP-10)."""
    if request.method == "GET":
        return _shop_page(request, shop_of(request.workshop, key), turn_off_asked=True)
    try:
        turned = services.turn_off(request.workshop, key)
    except StillToPay as refused:
        return _shop_page(request, refused.shop, still_to_pay=refused.to_pay, turn_off_asked=True)
    messages.success(request, _("%(name)s turned off.") % {"name": turned.name})
    return _to(turned)


@page("spare_shop_ledgers", "suppliers.save_shop")
@require_http_methods(["GET", "POST"])
def turn_on_shop(request, key):
    """Turns a shop back on (SHOP-9)."""
    if request.method == "GET":
        return _shop_page(request, shop_of(request.workshop, key))
    turned = services.turn_on(request.workshop, key)
    messages.success(request, _("%(name)s turned on.") % {"name": turned.name})
    return _to(turned)


def _form(request, data=None, shop=None):
    """The card's form, with the boxes this person may see (SHOP-77)."""
    return ShopForm(
        data, shop=shop, may_see_phone=request.user.has_perm("suppliers.see_shop_phone")
    )


def _to(shop):
    return redirect("suppliers:shop", key=shop.pk)


def _added(request, shop):
    """The new shop's page, with its notice (SHOP-6)."""
    messages.success(request, _("%(name)s added.") % {"name": shop.name})
    return _to(shop)


def _repeat(request, saved):
    """A send whose key is already saved (SHOP-6). The same boxes are a double tap, and get the
    same answer. Anything else came from an old card, like a page brought back by Back, and was
    not saved, so the notice must say so: another name on the list, where it can be added, and
    another phone or address on the shop's page, where Edit shop is."""
    typed = {box: kept_as_typed(request.POST.get(box, "")) for box in _form(request).fields}
    name = typed.pop("name")
    if name and name.lower() != saved.name.lower():
        messages.warning(request, old_form_words(saved.name, name))
        return redirect("suppliers:spare_shops")
    if any(value != getattr(saved, box) for box, value in typed.items()):
        messages.warning(
            request,
            _(
                "This form already added %(name)s, so what you changed in it was not saved. "
                "Use Edit shop."
            )
            % {"name": saved.name},
        )
        return _to(saved)
    return _added(request, saved)


def _turned_off_words(shop):
    """A card that was open while someone turned the shop off saves nothing (SHOP-12)."""
    return _("Nothing was saved, because %(name)s is turned off.") % {"name": shop.name}


def _turned_off_first(request, shop):
    messages.warning(request, _turned_off_words(shop))
    return _to(shop)


def _nothing_changed(request):
    messages.info(request, _("Nothing changed, so nothing was saved."))


def _list_page(request, new_key, form, *, card_open=False):
    """The list, with New shop's card (SHOP-6, SHOP-13, SHOP-15 to SHOP-17)."""
    context = {
        "listed": spare_shops_for(request.workshop, request.branch),
        "new_key": new_key,
        "form": form,
        "card_open": card_open,
    }
    return render(request, "suppliers/spare_shops.html", context)


def _history_asked(request):
    """What a shop's page shows of its history, as its address asks: anything it cannot read
    shows what the page opens on (SHOP-28, SHOP-45, PERIOD-9)."""
    form = PeriodForm(request.GET, offered=SHOP_PERIODS, first_period=SHOP_FIRST_PERIOD)
    seen_by = request.GET.get(SEEN_BY)
    return HistoryAsk(
        chosen=form.chosen(),
        seen_by=seen_by if seen_by in SeenBy.values else SeenBy.ORDERED,
        page=page_number(request.GET.get(PAGE)),
    )


def _shop_page(
    request,
    shop,
    form=None,
    *,
    edit_open=False,
    still_to_pay=None,
    turn_off_asked=False,
    part_card=None,
):
    """A shop's page: its figures over all time, its history as the address asks, and the card
    that is open over it, if any: Edit shop, why it was not turned off, or a part's."""
    asked = _history_asked(request)
    money = money_of(request.workshop, request.branch, shop)
    history = history_of(request.workshop, request.branch, shop, asked)
    address = reverse("suppliers:shop", kwargs={"key": shop.pk})
    context = {
        "shop": shop,
        "money": money,
        "history": history,
        "form": form or _form(request, shop=shop),
        "edit_open": edit_open,
        # How much keeps the shop turned on, in every branch together when the service said it.
        "still_to_pay": money.to_pay if still_to_pay is None else still_to_pay,
        "turn_off_asked": turn_off_asked,
        "page_address": address,
        "period_menu": asked.chosen.menu(address, asked.period_keep),
        "period_keep": asked.period_keep,
        # The page a part's card comes back to: the one that really shows.
        "card_query": Behind(shop, history.asked).card_query,
        "part_card": part_card,
        # A part's card has an address of its own, so the page names the menu row it lights
        # (ROLE-37).
        "own_tab": "suppliers:spare_shops",
    }
    return render(request, "suppliers/shop.html", context)


# ---------------------------------------------------------------------------------------
# Parts in hand
# ---------------------------------------------------------------------------------------


@page("parts_in_hand", "suppliers.see_parts_in_hand")
@require_GET
def parts_in_hand(request):
    """Parts in hand, with a new part's key in Add a part's address (SHOP-33 to SHOP-37). Floor's
    page has no price, not even in its code (SHOP-32)."""
    return _hand_page(request)


@page("parts_in_hand", "suppliers.save_part_in_hand")
@require_http_methods(["GET", "POST"])
def add_part(request, key):
    """Adds a part in hand, once (SHOP-33, SHOP-37). A refused card opens again with what was
    typed."""
    # First, so a double tap gets the answer of the first send.
    saved = saved_part(request.workshop, request.branch, key)
    if saved is not None:
        if request.method == "POST":
            return _part_repeat(request, saved)
        return redirect("suppliers:parts_in_hand")
    if request.method == "GET":
        return _hand_page(request, key, _add_form(request), add_open=True)
    form = _add_form(request, request.POST)
    if form.is_valid():
        try:
            part = services.add_part(
                request.workshop, request.branch, key, request.user, **form.cleaned_data
            )
        except ShopTurnedOff:
            # Turned off since the form opened: the box says it as it does for any such shop.
            form.add_error("shop", form.fields["shop"].error_messages["invalid_choice"])
        except ValidationError as refused:
            form.add_error(None, refused)
        else:
            return _part_added(request, part)
    form.point_at_the_problem()
    return _hand_page(request, key, form, add_open=True)


def _add_form(request, data=None):
    """Add a part's row, with a price box only for a role that types a shop price (SHOP-32)."""
    return AddPartForm(
        data,
        workshop=request.workshop,
        may_price=request.user.has_perm("suppliers.save_shop_price"),
    )


def _part_added(request, part):
    """Parts in hand, with its notice. Floor's says to inform the office, v1's words, because only
    the office prices the part (SHOP-32)."""
    words = {"part": part.name, "shop": part.shop.name}
    if request.user.has_perm("suppliers.save_shop_price"):
        messages.success(request, _("%(part)s added to %(shop)s.") % words)
    else:
        messages.success(request, _("%(part)s added. Inform the office after adding.") % words)
    return redirect("suppliers:parts_in_hand")


def _part_repeat(request, saved):
    """A send whose key is already saved (SHOP-33). The same boxes are a double tap, and get the
    same answer. Anything else came from an old form, and was not saved, so the notice says so."""
    form = _add_form(request, request.POST)
    form.is_valid()
    typed = form.cleaned_data
    if all(typed.get(box) == getattr(saved, box) for box in form.fields):
        return _part_added(request, saved)
    name = typed.get("name")
    if name and name.lower() != saved.name.lower():
        messages.warning(request, old_form_words(saved.name, name))
    else:
        messages.warning(
            request,
            _("This form already added %(name)s, so what you changed in it was not saved.")
            % {"name": saved.name},
        )
    return redirect("suppliers:parts_in_hand")


def _hand_page(request, new_key=None, form=None, *, add_open=False, part_card=None):
    """Parts in hand: Add a part, closed until it is tapped, then a card for each shop (SHOP-35 to
    SHOP-37), with a part's card over it when one is open."""
    context = {
        "in_hand": parts_in_hand_for(request.workshop, request.branch),
        "new_key": new_key or uuid.uuid7(),
        "form": form or _add_form(request),
        "add_open": add_open,
        "part_card": part_card,
        "own_tab": "suppliers:parts_in_hand",
    }
    return render(request, "suppliers/parts_in_hand.html", context)


# ---------------------------------------------------------------------------------------
# A part's cards, over its shop's page or over Parts in hand
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Behind:
    """The page a part's card opened over, and goes back to (SHOP-38): a shop's page with its
    period, day and page, or Parts in hand when there is no shop."""

    shop: Shop | None = None
    asked: HistoryAsk | None = None

    @property
    def address(self):
        if self.shop is None:
            return reverse("suppliers:parts_in_hand")
        return reverse("suppliers:shop", kwargs={"key": self.shop.pk}) + self.asked.query

    @property
    def card_query(self):
        """What a card's own address holds, so it comes back here."""
        if self.shop is None:
            return ""
        return f"?{urlencode({BACK: self.shop.pk} | self.asked.keys)}"


def _behind(request):
    """The page this card opened over, from its address. Anything else is Parts in hand, so an
    address typed by hand leads nowhere but to these two pages."""
    try:
        key = uuid.UUID(request.GET.get(BACK, ""))
    except ValueError:
        return Behind()
    shop = saved_shop(request.workshop, key)
    return Behind(shop, _history_asked(request)) if shop is not None else Behind()


@dataclass(frozen=True)
class PartCard:
    """A part's card, as its template shows it: its change or its delete, the part, the form, the
    key its send keeps the change under, and the page behind. `changed_first` says someone else
    changed the part while the card was open (SHOP-82)."""

    template: str
    part: object
    form: object
    key: uuid.UUID
    behind: Behind
    delete_key: uuid.UUID | None = None
    changed_first: bool = False


CHANGE_CARD = "suppliers/_change_card.html"
DELETE_CARD = "suppliers/_delete_card.html"


@page("spare_shop_ledgers", "suppliers.save_shop_price")
@require_http_methods(["GET", "POST"])
def change_part(request, key, change_key):
    """A part's card, from its pencil, and its save (SHOP-29, SHOP-30, SHOP-82). The address holds
    the change's own key, so a double tap keeps one change (SHOP-33). Then the page it opened over,
    at that part's row (SHOP-38)."""
    behind = _behind(request)
    part = saved_part(request.workshop, request.branch, key)
    if part is None:
        return _part_gone(request, key, behind)
    if not part.shop.is_active:
        return _shop_is_off(request, part.shop, behind)
    if request.method == "GET":
        kept = kept_change(request.workshop, request.branch, change_key)
        if kept is not None:
            # Back to a card that was saved: its key is used, and the part's row has a new one.
            if kept.record_key != part.pk:
                raise Http404
            return whole_page_to(request, _row_address(request, behind, part))
        form = ChangePartForm(part=part)
        return _card(request, _change_card(part, form, change_key, behind))
    form = ChangePartForm(request.POST, part=part)
    if form.is_valid():
        changes = form.changes()
        if not changes:
            _nothing_changed(request)
            return redirect(_row_address(request, behind, part))
        try:
            saved = services.change_part(
                request.workshop,
                request.branch,
                key,
                change_key,
                request.user,
                changes=changes,
                opened=form.opened(),
                reason=form.cleaned_data.get("reason", ""),
            )
        except Http404:
            return _part_gone(request, key, behind)
        except ShopTurnedOff as refused:
            return _shop_is_off(request, refused.shop, behind)
        except PartChanged as changed:
            reason = {"reason": form.cleaned_data.get("reason", "")}
            fresh = ChangePartForm(part=changed.part, initial=reason)
            # A new key, because this one may have kept a change already.
            card = _change_card(changed.part, fresh, uuid.uuid7(), behind, changed_first=True)
            return _card(request, card)
        except ValidationError as refused:
            form.add_error(None, refused)
        else:
            messages.success(request, _("%(name)s updated.") % {"name": saved.name})
            return redirect(_row_address(request, behind, saved))
    form.point_at_the_problem()
    return _card(request, _change_card(part, form, change_key, behind))


@page("spare_shop_ledgers", "suppliers.save_shop_price")
@require_http_methods(["GET", "POST"])
def delete_part(request, key, change_key):
    """Deletes a part after its question, with the reason (SHOP-31). The address holds the key the
    delete is kept under, so a double tap keeps one (SHOP-33). Then the page it opened over."""
    behind = _behind(request)
    part = saved_part(request.workshop, request.branch, key)
    form = DeletePartForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        try:
            kept = services.delete_part(
                request.workshop,
                request.branch,
                key,
                change_key,
                request.user,
                reason=form.cleaned_data["reason"],
            )
        except Http404:
            return _part_gone(request, key, behind)
        except ShopTurnedOff as refused:
            return _shop_is_off(request, refused.shop, behind)
        except ValidationError as refused:
            form.add_error(None, refused)
        else:
            messages.success(
                request,
                _("Deleted, and kept in the change history: %(part)s.") % {"part": kept.label},
            )
            return redirect(behind.address)
    if part is None:
        return _part_gone(request, key, behind)
    if not part.shop.is_active:
        return _shop_is_off(request, part.shop, behind)
    return _card(request, PartCard(DELETE_CARD, part, form, change_key, behind))


@page("spare_shop_ledgers", "suppliers.see_shops")
@require_GET
def part_sum(request):
    """The sum of a quantity and a price as they are typed, like 4 x 3,400 = 13,600, for the line
    under them (SHOP-24). Nothing while either cannot be read: its own box says so when it is
    sent."""
    form = SumForm(request.GET)
    typed = form.cleaned_data if form.is_valid() else None
    found = sum_parts(typed["quantity"], typed["shop_price"]) if typed else None
    return render(request, "suppliers/_sum.html", {"sum": found})


def _change_card(part, form, change_key, behind, *, changed_first=False):
    return PartCard(
        CHANGE_CARD,
        part,
        form,
        change_key,
        behind,
        delete_key=uuid.uuid7(),
        changed_first=changed_first,
    )


def _card(request, card):
    """A part's card: alone for htmx, which puts it over the page already open, or with its page
    behind it, so it works with no script."""
    if asks_for_a_part(request):
        return render(request, card.template, {"part_card": card})
    if card.behind.shop is None:
        return _hand_page(request, part_card=card)
    return _shop_page(request, card.behind.shop, part_card=card)


def _row_address(request, behind, part):
    """The page the card opened over, at this part's row, which shows lit (SHOP-38): the page of
    the history the row is on now, because a new day may have moved it."""
    if behind.shop is not None:
        asked = asked_with(request.workshop, request.branch, behind.shop, behind.asked, part)
        behind = Behind(behind.shop, asked)
    return f"{behind.address}#part-{part.pk}"


#: What a page says about a part that someone deleted while its card was open (SHOP-82): on a
#: save, and when the card is only asked for.
DELETED_FIRST = gettext_lazy("%(part)s was deleted by %(who)s on %(when)s, so nothing was saved.")
DELETED_ALREADY = gettext_lazy("%(part)s is deleted already, by %(who)s on %(when)s.")


def _part_gone(request, key, behind):
    """A card for a part that someone deleted meanwhile: the page says who deleted it, and when
    (SHOP-82). Any other key is not found (ROLE-10)."""
    kept = kept_delete(request.workshop, request.branch, key)
    if kept is None:
        raise Http404
    words = DELETED_FIRST if request.method == "POST" else DELETED_ALREADY
    messages.warning(
        request,
        words
        % {
            "part": kept.label,
            "who": kept.by.shown_name(),
            "when": date_format(timezone.localtime(kept.at), "DATETIME_FORMAT"),
        },
    )
    return whole_page_to(request, behind.address)


def _shop_is_off(request, shop, behind):
    """A part's card for a shop that is turned off changes nothing (SHOP-12): a send from a card
    opened before it was turned off, or a pencil on a page as old."""
    if request.method == "POST":
        messages.warning(request, _turned_off_words(shop))
    else:
        messages.warning(
            request,
            _("%(name)s is turned off. Turn it on first, to change anything on it.")
            % {"name": shop.name},
        )
    return whole_page_to(request, behind.address)
