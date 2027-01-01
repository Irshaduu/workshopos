"""Pages of suppliers: thin, from the request to a form, a service and the answer (ADR-0005).

The pages: the two lists of shops, Spare shops and Stock shops, a shop's page, its statement, New
purchase with a purchase's change, and Parts in hand. What the two lists do alike has one body, with
a view of its own for each list, because a page's mark names its module (ADR-0026). A GET on an
address that saves shows the page it belongs to, with its card open when it has one: so a card works
with no script (docs/DESIGN.md), and a session that ended while someone saved comes back to a real
page (SIGN-38).

Some cards come only when they are asked for: a part's change, a delete, and a shop's payments.
Each opens over the page its link is on, a shop's page as it was left or Parts in hand. Its address
names that page, so every answer goes back to it (SHOP-38). With a script, htmx asks for the card
alone and the page stays as it is.
"""

import datetime
import uuid
from dataclasses import dataclass, field
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import redirect, render
from django.template.defaultfilters import floatformat
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods

from apps.accounts.decorators import page
from apps.audit.selectors import figures_after, figures_before
from apps.audit.services import PastTheWindow
from apps.core.forms import (
    FORM_USED,
    old_form_change_words,
    old_form_words,
    point_at_the_problem,
    refuse,
)
from apps.core.htmx import asks_for_a_part, whole_page_to
from apps.core.money import PaymentMethod
from apps.core.pages import page_number
from apps.core.pdf import pdf_answer
from apps.core.text import kept_as_typed
from apps.inventory.services import ProductTurnedOff
from apps.suppliers import services
from apps.suppliers.forms import (
    ADD_DISCOUNT,
    AddPartForm,
    AmountsForm,
    ChangePartForm,
    DeleteForm,
    PayForm,
    ShopForm,
    SumForm,
    sum_parts,
)
from apps.suppliers.models import (
    Purchase,
    ShopDiscount,
    ShopKind,
    ShopPart,
    ShopPayment,
)
from apps.suppliers.names_selectors import part_to_check
from apps.suppliers.selectors import (
    MONEY_RECORDS,
    STATEMENT_LINES,
    ShopMoney,
    ShopPayments,
    WhatIsLeft,
    asked_with,
    delete_refusal,
    history_of,
    is_as_typed,
    kept_payment,
    left_after,
    lines_of,
    money_of,
    money_without,
    other_account_of,
    paid_on_the_spot,
    parts_in_hand_for,
    payments_count,
    payments_of,
    product_is_off_words,
    products_bought,
    purchases_of,
    saved_by_card,
    saved_part,
    saved_pay,
    saved_record,
    saved_shop,
    shelves_without,
    shop_of,
    shops_for,
    statement_file_name,
    statement_of,
    was_deleted,
    window_refusal,
)
from apps.suppliers.services import (
    PartChanged,
    PayMoved,
    ShopTurnedOff,
    StillToPay,
    TypedPay,
    check_pay,
)
from apps.suppliers.shop_pages import (
    SHOP_PAGES,
    Behind,
    behind_of,
    gone,
    history_asked,
    nothing_changed,
    page_of,
    shop_is_off,
    that_shows,
    turned_off_words,
)
from apps.workshops.services import KeyUsed

#: The page of the payments' card, in its address, beside the page of the history behind it.
PAYMENTS_PAGE = "payments_page"
#: What a box that cannot be read holds, so it is never equal to a saved value.
UNREAD = object()


# ---------------------------------------------------------------------------------------
# The two lists of shops, and a shop's page
# ---------------------------------------------------------------------------------------


#: Each kind's two templates: its list, and a shop's page.
LIST_TEMPLATES = {
    ShopKind.SPARE: "suppliers/spare_shops.html",
    ShopKind.STOCK: "suppliers/stock_shops.html",
}
SHOP_TEMPLATES = {
    ShopKind.SPARE: "suppliers/spare_shop.html",
    ShopKind.STOCK: "suppliers/stock_shop.html",
}


@page("spare_shop_ledgers", "suppliers.see_shops")
@require_GET
def spare_shops(request):
    """The Spare shops list (SHOP-15)."""
    return _list_page(request, ShopKind.SPARE)


@page("stock_shop_ledgers", "suppliers.see_shops")
@require_GET
def stock_shops(request):
    """The Stock shops list, the Spare shops list's twin (STOCK-15)."""
    return _list_page(request, ShopKind.STOCK)


@page("spare_shop_ledgers", "suppliers.save_shop")
@require_http_methods(["GET", "POST"])
def new_shop(request, key):
    """Adds a spare shop (SHOP-6)."""
    return _new_shop(request, ShopKind.SPARE, key)


@page("stock_shop_ledgers", "suppliers.save_shop")
@require_http_methods(["GET", "POST"])
def new_stock_shop(request, key):
    """Adds a stock shop (SHOP-6, STOCK-15)."""
    return _new_shop(request, ShopKind.STOCK, key)


def _new_shop(request, kind, key):
    """Adds a shop to the list of its kind, once, and opens its page (SHOP-2, SHOP-6). A refused
    card opens again with what was typed (SHOP-8)."""
    # First, because the form's checks would refuse a repeat as a taken name.
    saved = saved_shop(request.workshop, key)
    if saved is not None:
        return _repeat(request, saved) if request.method == "POST" else _to(saved)
    if request.method == "GET":
        return _list_page(request, kind, key, _form(request), card_open=True)
    form = _form(request, request.POST)
    if form.is_valid():
        try:
            shop = services.add_shop(request.workshop, key, kind=kind, **form.cleaned_data)
        except ValidationError as refused:
            form.add_error("name", refused.messages)
        else:
            return _added(request, shop)
    return _list_page(request, kind, key, form, card_open=True)


@page("spare_shop_ledgers", "suppliers.save_shop")
@require_http_methods(["GET", "POST"])
def add_cash_purchase(request):
    """Makes the workshop's Cash purchase, from one tap on the list, and opens its page (SHOP-66,
    SHOP-68). It needs no key in its address: there is one for a workshop, so a second tap gets the
    same answer."""
    if request.method == "GET":
        return _list_page(request, ShopKind.SPARE)
    return _added(request, services.add_cash_purchase(request.workshop))


@page("spare_shop_ledgers", "suppliers.see_shops")
@require_GET
def shop(request, key):
    """A spare shop's page, turned on or off (SHOP-12, SHOP-44 to SHOP-46). Its address keeps the
    period, the day its history is seen by, and the page (SHOP-28, SHOP-45)."""
    return _shop_page(request, shop_of(request.workshop, key, kind=ShopKind.SPARE))


@page("stock_shop_ledgers", "suppliers.see_shops")
@require_GET
def stock_shop(request, key):
    """A stock shop's page, turned on or off (STOCK-17). Its address keeps the period and the page
    (SHOP-45)."""
    return _shop_page(request, shop_of(request.workshop, key, kind=ShopKind.STOCK))


@page("spare_shop_ledgers", "suppliers.save_shop")
@require_http_methods(["GET", "POST"])
def edit_shop(request, key):
    return _edit_shop(request, ShopKind.SPARE, key)


@page("stock_shop_ledgers", "suppliers.save_shop")
@require_http_methods(["GET", "POST"])
def edit_stock_shop(request, key):
    return _edit_shop(request, ShopKind.STOCK, key)


def _edit_shop(request, kind, key):
    """Changes a shop's name, phone and address: only what this person changed (SHOP-7). A
    refused card opens again with what was typed (SHOP-8). Cash purchase has no Edit (SHOP-67)."""
    found = shop_of(request.workshop, key, kind=kind, is_cash_purchase=False)
    if request.method == "GET":
        return _shop_page(request, found, edit_open=True)
    if not found.is_active:
        return _turned_off_first(request, found)
    form = _form(request, request.POST, shop=found)
    if form.is_valid():
        changes = form.changes()
        if not changes:
            nothing_changed(request)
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
    return _turn_off_shop(request, ShopKind.SPARE, key)


@page("stock_shop_ledgers", "suppliers.save_shop")
@require_http_methods(["GET", "POST"])
def turn_off_stock_shop(request, key):
    return _turn_off_shop(request, ShopKind.STOCK, key)


def _turn_off_shop(request, kind, key):
    """Turns a shop off. It asks no question: Turn on undoes it, on the same page (SHOP-11). While
    anything is to pay, the page says how much instead (SHOP-10). Cash purchase has no Turn off
    (SHOP-67)."""
    found = shop_of(request.workshop, key, kind=kind, is_cash_purchase=False)
    if request.method == "GET":
        return _shop_page(request, found, turn_off_asked=True)
    try:
        turned = services.turn_off(request.workshop, key)
    except StillToPay as refused:
        return _shop_page(request, refused.shop, still_to_pay=refused.to_pay, turn_off_asked=True)
    messages.success(request, _("%(name)s turned off.") % {"name": turned.name})
    return _to(turned)


@page("spare_shop_ledgers", "suppliers.save_shop")
@require_http_methods(["GET", "POST"])
def turn_on_shop(request, key):
    return _turn_on_shop(request, ShopKind.SPARE, key)


@page("stock_shop_ledgers", "suppliers.save_shop")
@require_http_methods(["GET", "POST"])
def turn_on_stock_shop(request, key):
    return _turn_on_shop(request, ShopKind.STOCK, key)


def _turn_on_shop(request, kind, key):
    """Turns a shop back on (SHOP-9)."""
    found = shop_of(request.workshop, key, kind=kind, is_cash_purchase=False)
    if request.method == "GET":
        return _shop_page(request, found)
    turned = services.turn_on(request.workshop, key)
    messages.success(request, _("%(name)s turned on.") % {"name": turned.name})
    return _to(turned)


def _form(request, data=None, shop=None):
    """The card's form, with the boxes this person may see (SHOP-77)."""
    return ShopForm(
        data, shop=shop, may_see_phone=request.user.has_perm("suppliers.see_shop_phone")
    )


def _to(shop, asked=None):
    """A shop's page, as it was left when `asked` says how: its period, its day and its page."""
    return redirect(page_of(shop) + (asked.query if asked is not None else ""))


def _added(request, shop):
    """The new shop's page, with its notice (SHOP-6)."""
    messages.success(request, _("%(name)s added.") % {"name": shop.shown_name()})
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
        return redirect(SHOP_PAGES[saved.kind].shops)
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


def _turned_off_first(request, shop, asked=None):
    messages.warning(request, turned_off_words(shop))
    return _to(shop, asked)


def _list_page(request, kind, new_key=None, form=None, *, card_open=False):
    """The list of one kind of shop, with New shop's card, whose address holds a new shop's key
    (SHOP-6, SHOP-13, SHOP-15 to SHOP-17, STOCK-15)."""
    context = {
        "listed": shops_for(request.workshop, request.branch, kind),
        "pages": SHOP_PAGES[kind],
        "new_key": new_key or uuid.uuid7(),
        "form": form or _form(request),
        "card_open": card_open,
    }
    return render(request, LIST_TEMPLATES[kind], context)


def _shop_page(
    request,
    shop,
    form=None,
    *,
    edit_open=False,
    still_to_pay=None,
    turn_off_asked=False,
    pay=None,
    asked_card=None,
):
    """A shop's page: its figures over all time, Record a payment while it is turned on, its history
    as the address asks, and the card that is open over it, if any: Edit shop, why it was not turned
    off, Pay's question, or a card that was asked for. Cash purchase has no Record a payment: each
    part there is paid with its price (SHOP-71)."""
    asked = history_asked(request, shop)
    money = money_of(request.workshop, request.branch, shop)
    if shop.kind == ShopKind.STOCK:
        history = purchases_of(request.workshop, request.branch, shop, asked, money.covered)
        products = products_bought(request.workshop, request.branch, purchase__shop=shop)
    else:
        history = history_of(request.workshop, request.branch, shop, asked, money.covered)
        products = {}
    address = page_of(shop)
    may_be_paid = shop.is_active and not shop.is_cash_purchase
    if not (may_be_paid and request.user.has_perm("suppliers.pay_shop")):
        pay = None
    elif pay is None:
        pay = PayRow(_pay_form(request, shop), uuid.uuid7())
    pages = SHOP_PAGES[shop.kind]
    other = other_account_of(request.workshop, request.branch, shop, money)
    context = {
        "shop": shop,
        "pages": pages,
        "money": money,
        # The same shop's account on the other list, with that list's pages (STOCK-16).
        "other": other,
        "other_pages": SHOP_PAGES[other.shop.kind] if other is not None else None,
        # Edit shop, Turn off and Turn on: for a shop that a person added (SHOP-67).
        "may_change": request.user.has_perm("suppliers.save_shop") and not shop.is_cash_purchase,
        "pay": pay,
        # What the figures in its boxes leave, for the line under them and its question (SHOP-89).
        "left": (pay.left or WhatIsLeft(money, other)) if pay else None,
        # Its payments and discounts of the period, behind the top block's button (SHOP-47).
        "payments_count": payments_count(request.workshop, request.branch, shop, asked.chosen),
        "history": history,
        # How many different products were ever bought from a stock shop, and New purchase's key
        # (STOCK-17, STOCK-29).
        "products": products.get(shop.pk, 0),
        "new_purchase_key": uuid.uuid7(),
        "form": form or _form(request, shop=shop),
        "edit_open": edit_open,
        # How much keeps the shop turned on, in every branch together when the service said it.
        "still_to_pay": money.to_pay if still_to_pay is None else still_to_pay,
        "turn_off_asked": turn_off_asked,
        "page_address": address,
        # The page as it is now, which every card and every send comes back to.
        "page_query": history.asked.query,
        "period_menu": asked.chosen.menu(address, asked.period_keep),
        "period_keep": asked.period_keep,
        "card_query": Behind(shop, history.asked).card_query,
        "asked_card": asked_card,
        # A card has an address of its own, so the page names the menu row it lights (ROLE-37).
        "own_tab": pages.shops,
    }
    return render(request, SHOP_TEMPLATES[shop.kind], context)


# ---------------------------------------------------------------------------------------
# Paying a shop
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PayRow:
    """Record a payment, as a shop's page shows it (SHOP-50): its boxes, and the key its next send
    saves under. `left` is what the figures in its boxes would do, None for the account as it stands
    (SHOP-89). While it asks its question, also what was typed, and whether something changed at the
    shop since the question was asked the first time (SHOP-52)."""

    form: PayForm
    key: uuid.UUID
    left: WhatIsLeft | None = None
    typed: TypedPay | None = None
    moved: bool = False
    #: The day its question calls today, read once: its Pay sends it too, so a question left open
    #: past midnight saves nothing under the day before (CHANGE-20).
    today: datetime.date = field(default_factory=lambda: timezone.localdate())

    @property
    def is_today(self):
        """Whether it is paid today, India time: another day shows in the question, in amber."""
        return self.typed.paid_on == self.today

    @property
    def method_words(self):
        return PaymentMethod(self.typed.method).label


def _pay_form(request, shop, data=None):
    asks_at = reverse(SHOP_PAGES[shop.kind].what_is_left, kwargs={"key": shop.pk})
    return PayForm(data, workshop=request.workshop, user=request.user, asks_at=asks_at)


@page("spare_shop_ledgers", "suppliers.pay_shop")
@require_http_methods(["GET", "POST"])
def pay_shop(request, key, new_key):
    return _pay_shop(request, ShopKind.SPARE, key, new_key)


@page("stock_shop_ledgers", "suppliers.pay_shop")
@require_http_methods(["GET", "POST"])
def pay_stock_shop(request, key, new_key):
    return _pay_shop(request, ShopKind.STOCK, key, new_key)


def _pay_shop(request, kind, key, new_key):
    """Records what was paid to a shop, its discount, or both (SHOP-50 to SHOP-57). A send is first
    answered with the question (SHOP-52), whose Pay sends the same boxes again, with what the
    question said of the account. The address holds the key both are saved under, so a double tap
    saves them once (SHOP-54), and the page's period, so the answer comes back to the page as it
    was. Cash purchase is never paid (SHOP-71)."""
    found = shop_of(request.workshop, key, kind=kind, is_cash_purchase=False)
    asked = history_asked(request)
    form = _pay_form(request, found, request.POST if request.method == "POST" else None)
    # First, because the form's checks would refuse a repeat, like a discount paid off already.
    saved = saved_pay(request.workshop, request.branch, new_key)
    if saved is not None:
        if saved.shop_id != found.pk:
            raise Http404
        if request.method == "GET":
            return _to(found, asked)
        # Sent again the next day, a repeat is still one: its day is saved already (CHANGE-20).
        form.saved_days = (saved.day,)
        # Only the question's Yes can be sent twice by a double tap. The row's own send was
        # answered with the question before anything was saved, so here it is an old page's.
        if "seen" in request.POST and form.is_valid() and form.typed().is_saved_as(saved):
            return _paid(request, found, saved, asked)
        return _pay_key_used(request, found, asked)
    if request.method == "GET":
        return _shop_page(request, found, pay=PayRow(form, new_key))
    if was_deleted(request.workshop, request.branch, new_key, *MONEY_RECORDS):
        return _pay_key_used(request, found, asked)
    if not found.is_active:
        return _turned_off_first(request, found, asked)
    if ADD_DISCOUNT in request.POST:
        # With no script: the page as it was typed, with the discount's box open and in use.
        form.fields["discount"].widget.attrs["autofocus"] = True
        return _row_again(request, found, form, new_key)
    if form.is_valid():
        typed = form.typed()
        moved = False
        try:
            if "seen" in request.POST:
                try:
                    saved = services.pay_shop(
                        request.workshop,
                        request.branch,
                        key,
                        new_key,
                        request.user,
                        typed,
                        seen=request.POST["seen"],
                    )
                except PayMoved:
                    moved = True
                else:
                    return _paid(request, found, saved, asked)
            left = check_pay(request.workshop, request.branch, request.user, found, typed)
            return _shop_page(request, found, pay=PayRow(form, new_key, left, typed, moved))
        except ShopTurnedOff as refused:
            return _turned_off_first(request, refused.shop, asked)
        except KeyUsed:
            return _pay_key_used(request, found, asked)
        except ValidationError as refused:
            refuse(form, refused)
    point_at_the_problem(form)
    return _row_again(request, found, form, new_key)


def _row_again(request, shop, form, new_key):
    """The page with the row as it was typed, and on its line what the figures in it leave, while
    both can be read and neither is refused (SHOP-89)."""
    left = left_after(request.workshop, request.branch, shop, **form.amounts())
    return _shop_page(request, shop, pay=PayRow(form, new_key, left))


def _paid(request, shop, saved, asked):
    """The shop's page as it was left, with its notice, for the first send and for a double tap
    alike: for all time when its period does not hold the day, so Payments has what was just saved
    (SHOP-54)."""
    words = {
        "shop": shop.shown_name(),
        "paid": floatformat(saved.payment.amount, "-2g") if saved.payment else "",
        "discount": floatformat(saved.discount.amount, "-2g") if saved.discount else "",
    }
    if not saved.discount:
        said = _("%(paid)s paid to %(shop)s.")
    elif not saved.payment:
        said = _("A discount of %(discount)s from %(shop)s saved.")
    else:
        said = _("%(paid)s paid to %(shop)s, with a discount of %(discount)s.")
    messages.success(request, said % words)
    return _to(shop, that_shows(asked, saved))


def _pay_key_used(request, shop, asked):
    """An old page sent again, like one brought back by Back: it already saved a payment, so nothing
    more is saved, and the page says so (SHOP-54). It shows all time, so Payments holds that one
    whatever its day."""
    messages.warning(
        request,
        _(
            "Nothing was saved, because this page had already saved a payment. Look in Payments, "
            "then type it again if it is not there."
        ),
    )
    return redirect(page_of(shop) + asked.all_time_query)


@page("spare_shop_ledgers", "suppliers.see_shops")
@require_GET
def what_is_left(request, key):
    return _what_is_left(request, ShopKind.SPARE, key)


@page("stock_shop_ledgers", "suppliers.see_shops")
@require_GET
def stock_shop_what_is_left(request, key):
    return _what_is_left(request, ShopKind.STOCK, key)


def _what_is_left(request, kind, key):
    """What the amount and the discount leave to pay, as they are typed in Record a payment, for the
    line under them (SHOP-89). It only reads: nothing is saved, and the question says it again."""
    found = shop_of(request.workshop, key, kind=kind, is_cash_purchase=False)
    form = AmountsForm(request.GET)
    left = left_after(request.workshop, request.branch, found, **form.amounts())
    return render(request, "suppliers/_what_is_left.html", {"form": form, "left": left})


@page("spare_shop_ledgers", "suppliers.see_shops")
@require_GET
def payments(request, key):
    return _payments(request, ShopKind.SPARE, key)


@page("stock_shop_ledgers", "suppliers.see_shops")
@require_GET
def stock_shop_payments(request, key):
    return _payments(request, ShopKind.STOCK, key)


def _payments(request, kind, key):
    """A shop's payments and discounts of its page's period, on a card over that page (SHOP-47), 15
    to a page. With no script, its address sends the page with the card open."""
    found = shop_of(request.workshop, key, kind=kind)
    asked = history_asked(request)
    listed = payments_of(
        request.workshop,
        request.branch,
        request.user,
        found,
        asked.chosen,
        page_number(request.GET.get(PAYMENTS_PAGE)),
    )
    return _card(request, AskedCard(PAYMENTS_CARD, Behind(found, asked), payments=listed))


# ---------------------------------------------------------------------------------------
# A shop's statement
# ---------------------------------------------------------------------------------------


@page("printed_shop_statement", "suppliers.see_shops")
@require_GET
def statement(request, key):
    """A spare shop's statement (SHOP-72)."""
    return _statement(request, ShopKind.SPARE, key)


@page("printed_shop_statement", "suppliers.see_shops")
@require_GET
def stock_shop_statement(request, key):
    """A stock shop's, which lists its purchases (STOCK-31)."""
    return _statement(request, ShopKind.STOCK, key)


def _statement(request, kind, key):
    """A shop's statement for the period its address asks, as it prints, with its PDF, turned on or
    off (SHOP-72 to SHOP-75, SHOP-86). Its address keeps the shop's page as it was left, so the back
    control goes there. A period too long for one paper says so in its place (SHOP-88). Cash
    purchase has none (SHOP-87)."""
    found = shop_of(request.workshop, key, kind=kind, is_cash_purchase=False)
    asked = history_asked(request, found)
    pages = SHOP_PAGES[kind]
    address = reverse(pages.statement, kwargs={"key": found.pk})
    made = statement_of(request.workshop, request.branch, found, asked.chosen)
    context = {
        "shop": found,
        "statement": made,
        "most_lines": STATEMENT_LINES,
        "back_address": page_of(found) + asked.query,
        "chosen": asked.chosen,
        "statement_address": address,
        "period_menu": asked.chosen.menu(address, asked.period_keep),
        "period_keep": asked.period_keep,
        "own_tab": pages.shops,
    }
    if made is not None:
        # The PDF reads the period alone: the day the history is seen by is not the paper's.
        pdf_address = reverse(pages.statement_pdf, kwargs={"key": found.pk})
        context["pdf_address"] = pdf_address + asked.chosen.query
        context["pdf_name"] = f"{statement_file_name(made)}.pdf"
    return render(request, "suppliers/statement.html", context)


@page("printed_shop_statement", "suppliers.see_shops")
@require_GET
def statement_pdf(request, key):
    return _statement_pdf(request, ShopKind.SPARE, key)


@page("printed_shop_statement", "suppliers.see_shops")
@require_GET
def stock_shop_statement_pdf(request, key):
    return _statement_pdf(request, ShopKind.STOCK, key)


def _statement_pdf(request, kind, key):
    """The same statement as one A4 PDF, named after the shop and the days (SHOP-74). A period too
    long for one goes to the statement's page, which says so (SHOP-88)."""
    found = shop_of(request.workshop, key, kind=kind, is_cash_purchase=False)
    chosen = history_asked(request).chosen
    made = statement_of(request.workshop, request.branch, found, chosen)
    if made is None:
        address = reverse(SHOP_PAGES[kind].statement, kwargs={"key": found.pk})
        return redirect(address + chosen.query)
    context = {"statement": made, "file_name": statement_file_name(made)}
    return pdf_answer(request, "suppliers/statement_pdf.html", context)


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
        except KeyUsed:
            saved = saved_part(request.workshop, request.branch, key)
            if saved is not None:
                # Another send of this form was saved at this same moment.
                return _part_repeat(request, saved)
            # Its part was deleted since: the form again as it was typed, under a new key.
            key = uuid.uuid7()
            form.add_error(None, FORM_USED)
        except ValidationError as refused:
            refuse(form, refused)
        else:
            return _part_added(request, part)
    point_at_the_problem(form)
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
    the office prices the part, and Floor never reads a price (SHOP-32). A part paid as it was
    saved says so (SHOP-69)."""
    words = {"part": part.name, "shop": part.shop.shown_name()}
    if not request.user.has_perm("suppliers.save_shop_price"):
        said = _("%(part)s added. Inform the office after adding.")
    elif (payment := paid_on_the_spot(request.workshop, request.branch, part)) is not None:
        said = _("%(part)s added to %(shop)s, and its payment of %(paid)s saved, dated %(day)s.")
        words |= _payment_words(payment)
    else:
        said = _("%(part)s added to %(shop)s.")
    messages.success(request, said % words)
    return redirect("suppliers:parts_in_hand")


def _payment_words(payment):
    return {"paid": floatformat(payment.amount, "-2g"), "day": date_format(payment.paid_on)}


def _kept_payment_words(kept):
    """The same from a kept change: how the part was paid, and how much (kept_payment())."""
    method, amount = kept
    return {"paid": floatformat(amount, "-2g"), "method": method.label}


def _part_repeat(request, saved):
    """A send whose key is already saved (SHOP-33). The same boxes are a double tap, and get the
    same answer. Anything else came from an old form, and was not saved, so the notice says so."""
    form = _add_form(request, request.POST)
    # Sent again the next day, a repeat is still one: its days are saved already (CHANGE-20).
    form.saved_days = (saved.ordered_on, saved.received_on)
    form.is_valid()
    read = form.cleaned_data
    # A box nobody can read holds nothing that was saved. The shop is compared by its key, because
    # one turned off since can no longer be chosen.
    typed = {box: read.get(box, UNREAD) for box in form.fields if box != "shop"}
    same_shop = request.POST.get("shop", "") == str(saved.shop_id)
    payment = paid_on_the_spot(request.workshop, request.branch, saved)
    if same_shop and is_as_typed(saved, payment, typed):
        return _part_added(request, saved)
    name = read.get("name")
    if name and name.lower() != saved.name.lower():
        messages.warning(request, old_form_words(saved.name, name))
    else:
        messages.warning(request, old_form_change_words(saved.name))
    return redirect("suppliers:parts_in_hand")


def _mark_the_name(request, form):
    """Puts the mark Check spelling on a part's name that has a word that nobody knows (NAME-20)."""
    name = form["name"].value() or ""
    form.fields["name"].widget.to_check = part_to_check(request.workshop, name)


def _hand_page(request, new_key=None, form=None, *, add_open=False, asked_card=None):
    """Parts in hand: Add a part, closed until it is tapped, then a card for each shop (SHOP-35 to
    SHOP-37), with a part's card over it when one is open."""
    form = form or _add_form(request)
    _mark_the_name(request, form)
    context = {
        "in_hand": parts_in_hand_for(request.workshop, request.branch),
        "new_key": new_key or uuid.uuid7(),
        "form": form,
        "add_open": add_open,
        "asked_card": asked_card,
        "own_tab": "suppliers:parts_in_hand",
    }
    return render(request, "suppliers/parts_in_hand.html", context)


# ---------------------------------------------------------------------------------------
# The cards that come when they are asked for, over a shop's page or over Parts in hand
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class AskedCard:
    """A card that was asked for, as its template shows it, and the page behind it. A part's change
    and a delete have the record, the form, and the key their send keeps the change under.
    `changed_first` says someone else changed the part while its card was open (SHOP-82), and
    `delete_refusal` why this person may not delete it now. A delete has what it would leave of the
    shop's figures; what goes with the record, the payment of a part paid on the spot (SHOP-71) or
    the discount of a payment (SHOP-60); and for a purchase what the shelf would then say
    (STOCK-28). A shop's payments have their rows (SHOP-47)."""

    template: str
    behind: Behind
    record: ShopPart | ShopPayment | ShopDiscount | Purchase | None = None
    form: object = None
    key: uuid.UUID | None = None
    delete_key: uuid.UUID | None = None
    delete_refusal: str | None = None
    changed_first: bool = False
    after: ShopMoney | None = None
    payment: ShopPayment | None = None
    discount: ShopDiscount | None = None
    payments: ShopPayments | None = None
    shelves: list | None = None

    @property
    def is_purchase(self):
        return isinstance(self.record, Purchase)

    @property
    def is_counted_since(self):
        """Whether a count since holds any of its goods, which may have gone back to the shop after
        it (STOCK-48)."""
        return any(one.is_held for one in self.shelves or ())

    @property
    def amount(self):
        """How much of the shop's money the record is: a part's may be empty."""
        return self.record.total if self.is_purchase else self.record.amount

    @property
    def is_payment(self):
        return isinstance(self.record, ShopPayment)

    @property
    def is_discount(self):
        return isinstance(self.record, ShopDiscount)

    @property
    def pages(self):
        """The pages of the kind of shop behind the card, for the links of its payments."""
        return SHOP_PAGES[self.behind.shop.kind]

    @property
    def delete_address(self):
        """Where this record's delete is sent, under the card's own key."""
        page_name = "suppliers:delete_part"
        if self.is_payment:
            page_name = SHOP_PAGES[self.record.shop.kind].delete_payment
        elif self.is_discount:
            page_name = "suppliers:delete_discount"
        elif self.is_purchase:
            page_name = "suppliers:delete_purchase"
        return reverse(page_name, kwargs={"key": self.record.pk, "change_key": self.key})

    @property
    def previous_query(self):
        return self._payments_query(self.payments.page - 1)

    @property
    def next_query(self):
        return self._payments_query(self.payments.page + 1)

    def _payments_query(self, page):
        """Another page of the payments, over the same page as it was left."""
        return f"?{urlencode(self.behind.asked.keys | {PAYMENTS_PAGE: page})}"


CHANGE_CARD = "suppliers/_change_card.html"
DELETE_CARD = "suppliers/_delete_card.html"
PAYMENTS_CARD = "suppliers/_payments_card.html"


@page("spare_shop_ledgers", "suppliers.save_shop_price")
@require_http_methods(["GET", "POST"])
def change_part(request, key, change_key):
    """A part's card, from its pencil, and its save (SHOP-29, SHOP-30, SHOP-82). The address holds
    the change's own key, so a double tap keeps one change (SHOP-33). Then the page it opened over,
    at that part's row (SHOP-38)."""
    behind = behind_of(request)
    part = saved_part(request.workshop, request.branch, key)
    if part is None:
        return gone(request, ShopPart, key, behind)
    if not part.shop.is_active:
        return shop_is_off(request, part.shop, behind)
    saved_already = saved_by_card(request.workshop, request.branch, part, change_key) is not None
    if request.method == "GET":
        if saved_already:
            # Back to a card that was saved: its key is used, and the part's row has a new one.
            return whole_page_to(request, _row_address(request, behind, part))
        form = _change_form(request, part)
        return _card(request, _change_card(request, part, form, change_key, behind))
    form = _change_form(request, part, request.POST)
    if form.is_valid():
        if form.nothing_typed() and not saved_already:
            nothing_changed(request)
            return redirect(_row_address(request, behind, part))
        try:
            saved = services.change_part(
                request.workshop,
                request.branch,
                key,
                change_key,
                request.user,
                typed=form.typed(),
                opened=form.opened(),
                reason=form.cleaned_data.get("reason", ""),
            )
        except Http404:
            return gone(request, ShopPart, key, behind)
        except ShopTurnedOff as refused:
            return shop_is_off(request, refused.shop, behind)
        except PastTheWindow as late:
            # The part was paid on the spot, and the card opened while Office still might change it.
            messages.warning(request, _("Nothing was saved. %(why)s") % {"why": late.words})
            return redirect(_row_address(request, behind, part))
        except PartChanged as changed:
            reason = {"reason": form.cleaned_data.get("reason", "")}
            fresh = _change_form(request, changed.part, initial=reason)
            # A new key, because this one may have kept a change already.
            card = _change_card(
                request, changed.part, fresh, uuid.uuid7(), behind, changed_first=True
            )
            return _card(request, card)
        except ValidationError as refused:
            refuse(form, refused)
        else:
            _part_updated(request, saved, change_key)
            return redirect(_row_address(request, behind, saved))
    point_at_the_problem(form)
    return _card(request, _change_card(request, part, form, change_key, behind))


def _change_form(request, part, data=None, **more):
    """A part's card, with its payment and what this person may still change of it when it was paid
    on the spot (SHOP-69, SHOP-71)."""
    payment = paid_on_the_spot(request.workshop, request.branch, part)
    refusal = window_refusal(request.workshop, request.branch, request.user, part)
    return ChangePartForm(data, part=part, payment=payment, refusal=refusal, **more)


def _part_updated(request, part, change_key):
    """The notice of a changed part, with what this change did to its payment when it is paid on the
    spot (SHOP-69, SHOP-71): the same words for a double tap."""
    words = {"name": part.name}
    said = _("%(name)s updated.")
    saved = saved_by_card(request.workshop, request.branch, part, change_key)
    if saved is not None and saved.payment is not None:
        said = _("%(name)s updated, and its payment of %(paid)s saved, dated %(day)s.")
        words |= _payment_words(saved.payment)
    elif saved is not None and (now := kept_payment(figures_after(saved.kept))) is not None:
        said = _("%(name)s updated, and its payment is now %(paid)s by %(method)s.")
        words |= _kept_payment_words(now)
    elif saved is not None and kept_payment(figures_before(saved.kept)) is not None:
        said = _("%(name)s updated, and its payment is deleted.")
    messages.success(request, said % words)


@page("spare_shop_ledgers", "suppliers.save_shop_price")
@require_http_methods(["GET", "POST"])
def delete_part(request, key, change_key):
    """Deletes a part after its question, with the reason (SHOP-31)."""
    return _delete_page(request, ShopPart, services.delete_part, key, change_key)


@page("spare_shop_ledgers", "suppliers.pay_shop")
@require_http_methods(["GET", "POST"])
def delete_payment(request, key, change_key):
    """Deletes a payment to a spare shop, with the discount saved with it, after its question, with
    the reason (SHOP-60 to SHOP-62)."""
    return _delete_page(
        request, ShopPayment, services.delete_payment, key, change_key, kind=ShopKind.SPARE
    )


@page("stock_shop_ledgers", "suppliers.pay_shop")
@require_http_methods(["GET", "POST"])
def delete_stock_payment(request, key, change_key):
    """The same for a payment to a stock shop (STOCK-17)."""
    return _delete_page(
        request, ShopPayment, services.delete_payment, key, change_key, kind=ShopKind.STOCK
    )


@page("shop_discounts", "suppliers.pay_shop")
@require_http_methods(["GET", "POST"])
def delete_discount(request, key, change_key):
    """Deletes a discount saved alone, of a shop of either kind, after its question, with the reason
    (SHOP-60 to SHOP-62)."""
    return _delete_page(request, ShopDiscount, services.delete_discount, key, change_key)


@page("stock_purchases", "suppliers.save_purchase", also="inventory.save_goods")
@require_http_methods(["GET", "POST"])
def delete_purchase(request, key, change_key):
    """Deletes a purchase with its goods after its question, with the reason (STOCK-28)."""
    return _delete_page(request, Purchase, services.delete_purchase, key, change_key)


def _delete_page(request, model, delete, key, change_key, *, kind=None):
    """A delete's question, and the delete itself. The address holds the key the delete is kept
    under, so a double tap keeps one (SHOP-33, SHOP-62). Then the page it opened over. A person who
    may not delete it now is told why, before anything is asked (CHANGE-12). A page of one kind of
    shop's records names that `kind`, and any other kind's record is not found. Nor is a discount
    saved with a payment, because it goes with that payment (SHOP-60)."""
    behind = behind_of(request)
    record = saved_record(request.workshop, request.branch, model, key)
    entry = saved_pay(request.workshop, request.branch, key) if model in MONEY_RECORDS else None
    if record is not None and (
        (kind is not None and record.shop.kind != kind)
        or (entry is not None and entry.record != record)
    ):
        raise Http404
    form = DeleteForm(request.POST if request.method == "POST" else None, model=model)
    if form.is_valid():
        try:
            kept = delete(
                request.workshop,
                request.branch,
                key,
                change_key,
                request.user,
                reason=form.cleaned_data["reason"],
            )
        except Http404:
            return gone(request, model, key, behind)
        except ShopTurnedOff as refused:
            return shop_is_off(request, refused.shop, behind)
        except PastTheWindow as late:
            return _too_late(request, late.words, behind)
        except ProductTurnedOff as refused:
            return _too_late(request, product_is_off_words(refused.product), behind)
        except ValidationError as refused:
            form.add_error(None, refused)
        else:
            words = {"record": kept.label}
            said = _("Deleted, and kept in the change history: %(record)s.")
            if model is ShopPart and (paid := kept_payment(figures_before(kept))) is not None:
                said = _(
                    "Deleted with its payment of %(paid)s by %(method)s, and kept in the change "
                    "history: %(record)s."
                )
                words |= _kept_payment_words(paid)
            elif model is ShopPayment and (off := figures_before(kept).get("discount")) is not None:
                said = _(
                    "Deleted with its discount of %(discount)s, and kept in the change history: "
                    "%(record)s."
                )
                words["discount"] = floatformat(off, "-2g")
            messages.success(request, said % words)
            return redirect(behind.address)
    if record is None:
        return gone(request, model, key, behind)
    if not record.shop.is_active:
        return shop_is_off(request, record.shop, behind)
    refusal = delete_refusal(request.workshop, request.branch, request.user, record)
    if refusal is not None:
        return _too_late(request, refusal, behind)
    is_part = isinstance(record, ShopPart)
    shelves = None
    if isinstance(record, Purchase):
        lines = lines_of(request.workshop, request.branch, record)
        off = next((line.product for line in lines if not line.product.is_active), None)
        if off is not None:
            return _too_late(request, product_is_off_words(off), behind)
        shelves = shelves_without(request.workshop, request.branch, lines)
    card = AskedCard(
        DELETE_CARD,
        behind,
        record=record,
        form=form,
        key=change_key,
        after=money_without(
            request.workshop, request.branch, *(entry.records if entry else [record])
        ),
        payment=paid_on_the_spot(request.workshop, request.branch, record) if is_part else None,
        discount=entry.discount_with_it if entry else None,
        shelves=shelves,
    )
    return _card(request, card)


def _too_late(request, why, behind):
    """Office past the edit window or the back-date limit, the payment of a part alone, or goods of
    a turned-off product: nothing is deleted, and the page says why, and who can or what to do
    instead (SHOP-61, SHOP-71, STOCK-5, CHANGE-12, CHANGE-21)."""
    messages.warning(request, _("Nothing was deleted. %(why)s") % {"why": why})
    return whole_page_to(request, behind.address)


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


def _change_card(request, part, form, change_key, behind, *, changed_first=False):
    _mark_the_name(request, form)
    return AskedCard(
        CHANGE_CARD,
        behind,
        record=part,
        form=form,
        key=change_key,
        delete_key=uuid.uuid7(),
        delete_refusal=delete_refusal(request.workshop, request.branch, request.user, part),
        changed_first=changed_first,
    )


def _card(request, card):
    """A card that was asked for: alone for htmx, which puts it over the page already open, or with
    its page behind it, so it works with no script."""
    if asks_for_a_part(request):
        return render(request, card.template, {"asked_card": card})
    if card.behind.shop is None:
        return _hand_page(request, asked_card=card)
    return _shop_page(request, card.behind.shop, asked_card=card)


def _row_address(request, behind, part):
    """The page the card opened over, at this part's row, which shows lit (SHOP-38): the page of
    the history the row is on now, because a new day may have moved it."""
    if behind.shop is not None:
        asked = asked_with(request.workshop, request.branch, behind.shop, behind.asked, part)
        behind = Behind(behind.shop, asked)
    return f"{behind.address}#part-{part.pk}"
