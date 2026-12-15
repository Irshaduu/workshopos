"""Pages of suppliers: thin, from the request to a form, a service and the answer (ADR-0005).

Two pages, the Spare shops list and a shop's page, and the addresses that save. A GET on one of
those shows the page it belongs to, with its card open when it has one: so a card works with no
script (docs/DESIGN.md), and a session that ended while someone saved comes back to a real page
(SIGN-38).
"""

import uuid

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods

from apps.accounts.decorators import page
from apps.core.forms import old_form_words
from apps.core.text import kept_as_typed
from apps.suppliers.forms import ShopForm
from apps.suppliers.selectors import saved_shop, shop_of, spare_shops_for
from apps.suppliers.services import ShopTurnedOff, add_shop, change_shop, turn_off, turn_on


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
            shop = add_shop(request.workshop, key, **form.cleaned_data)
        except ValidationError as refused:
            form.add_error("name", refused.messages)
        else:
            return _added(request, shop)
    return _list_page(request, key, form, card_open=True)


@page("spare_shop_ledgers", "suppliers.see_shops")
@require_GET
def shop(request, key):
    """A shop's page, turned on or off (SHOP-12)."""
    found = shop_of(request.workshop, key)
    return _shop_page(request, found, _form(request, shop=found))


@page("spare_shop_ledgers", "suppliers.save_shop")
@require_http_methods(["GET", "POST"])
def edit_shop(request, key):
    """Changes a shop's name, phone and address: only what this person changed (SHOP-7). A
    refused card opens again with what was typed (SHOP-8)."""
    found = shop_of(request.workshop, key)
    if request.method == "GET":
        return _shop_page(request, found, _form(request, shop=found), card_open=True)
    if not found.is_active:
        return _turned_off_first(request, found)
    form = _form(request, request.POST, shop=found)
    if form.is_valid():
        changes = form.changes()
        if not changes:
            messages.info(request, _("Nothing changed, so nothing was saved."))
            return _to(found)
        try:
            changed = change_shop(request.workshop, key, changes=changes)
        except ShopTurnedOff as refused:
            return _turned_off_first(request, refused.shop)
        except ValidationError as refused:
            form.add_error("name", refused.messages)
        else:
            messages.success(request, _("%(name)s updated.") % {"name": changed.name})
            return _to(changed)
    return _shop_page(request, found, form, card_open=True)


@page("spare_shop_ledgers", "suppliers.save_shop")
@require_http_methods(["GET", "POST"])
def turn_off_shop(request, key):
    """Turns a shop off. It asks no question: Turn on undoes it, on the same page (SHOP-11)."""
    return _turn(request, key, turn_off, _("%(name)s turned off."))


@page("spare_shop_ledgers", "suppliers.save_shop")
@require_http_methods(["GET", "POST"])
def turn_on_shop(request, key):
    """Turns a shop back on (SHOP-9)."""
    return _turn(request, key, turn_on, _("%(name)s turned on."))


def _turn(request, key, turn, done):
    """A send turns the shop off or on, and its page says so. A GET only shows the page."""
    if request.method == "GET":
        found = shop_of(request.workshop, key)
        return _shop_page(request, found, _form(request, shop=found))
    turned = turn(request.workshop, key)
    messages.success(request, done % {"name": turned.name})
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


def _turned_off_first(request, shop):
    """A card that was open while someone turned the shop off saves nothing (SHOP-12)."""
    messages.warning(
        request, _("Nothing was saved, because %(name)s is turned off.") % {"name": shop.name}
    )
    return _to(shop)


def _list_page(request, new_key, form, *, card_open=False):
    """The list, with New shop's card (SHOP-6, SHOP-13, SHOP-15 to SHOP-17)."""
    turned_on, turned_off = spare_shops_for(request.workshop)
    context = {
        "shops": turned_on,
        "turned_off": turned_off,
        "new_key": new_key,
        "form": form,
        "card_open": card_open,
    }
    return render(request, "suppliers/spare_shops.html", context)


def _shop_page(request, shop, form, *, card_open=False):
    """A shop's page, with Edit shop's card, which only a shop turned on has (SHOP-12)."""
    context = {"shop": shop, "form": form, "card_open": card_open}
    return render(request, "suppliers/shop.html", context)
