"""Pages of a purchase of stock: New purchase, a purchase's change, and what its page asks for as a
bill is typed (ADR-0005, docs/rules/stock.md, STOCK-19 to STOCK-29). Its delete is with the other
deletes, in views.py, because its card and its question are theirs.

One page does it all (suppliers/purchase.html). What a bill still needs stands at its own place on
it, while it is typed and when it comes back unsaved; only what its total leaves is asked on a card
over it, once the rest is done (STOCK-37). The page works with no script: then the search has a
button of its own, and the page comes back whole with what it found.
"""

import json
import uuid
from dataclasses import dataclass, replace
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.template.defaultfilters import floatformat
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods

from apps.accounts.decorators import page
from apps.audit.selectors import figures_after, figures_before, kept_change
from apps.core.forms import (
    FORM_USED,
    key_sent,
    point_at_the_problem,
    point_at_the_question,
    refuse,
)
from apps.core.htmx import asks_for_a_part
from apps.core.text import kept_as_typed
from apps.inventory.forms import StockSearchForm, product_form
from apps.inventory.selectors import (
    categories_with_products,
    product_of,
    products_found,
    saved_product,
)
from apps.inventory.services import ProductTurnedOff, SameName, add_product
from apps.suppliers import services
from apps.suppliers.forms import (
    CARD_BOXES,
    PURCHASE_IDS,
    GoodsRow,
    PurchaseForm,
    quantity_box,
    rows_sent,
    rows_with,
)
from apps.suppliers.models import Purchase, Shop, ShopKind
from apps.suppliers.purchase_check import (
    NO_ANSWERS,
    ask_on_the_page,
    check_purchase,
    months_back,
    read_bill,
)
from apps.suppliers.selectors import (
    FOUND_MOST,
    HistoryAsk,
    asked_with_purchase,
    brought_nothing_lately,
    has_usual_products,
    last_bills,
    lines_of,
    money_up_to,
    numbers_after,
    numbers_after_change,
    product_is_off_words,
    products_by_key,
    purchase_stamp,
    saved_record,
    shop_of,
    usual_products,
    was_deleted,
)
from apps.suppliers.services import (
    MONEY_OF_A_PURCHASE,
    WHY_PURCHASE_CHANGES,
    Asks,
    PurchaseChanged,
    ShopTurnedOff,
)
from apps.suppliers.shop_pages import (
    BACK,
    SHOP_PAGES,
    Behind,
    behind_of,
    for_all_time,
    gone,
    history_asked,
    nothing_changed,
    page_of,
    shop_is_off,
    that_shows,
)
from apps.workshops.services import KeyUsed

#: What an ask from inside a purchase's page is for, in its address. None of them saves: the figures
#: as they are typed, the question's as its GST is, the products a search finds, and the row of one.
DO = "do"
READ, READ_LEFT, FIND, ADD = "read", "left", "find", "add"
#: What a page that came back unsaved sends with each later ask, so it goes on saying what is
#: missing (STOCK-37).
TRIED = "tried"
#: The key of the purchase that a change's page is about, in the address of New product's card.
CHANGED = "changed"
#: What the page's script hears when the product that was found has its row: the quantity's box of
#: that row, which then has the keyboard (suppliers/purchase.js, STOCK-22).
ROW_READY = "row-ready"


@page("stock_purchases", "suppliers.save_purchase", also="inventory.save_goods")
@require_http_methods(["GET", "POST"])
def new_purchase(request, key, new_key):
    """Types a purchase from a stock shop's bill, and saves it once (STOCK-19 to STOCK-29). A send
    is saved with no question when the bill is a usual one; else the page comes back with what it
    needs, each thing at its own place (STOCK-37). Then the shop's page as it was left, at the
    purchase."""
    found = shop_of(request.workshop, key, kind=ShopKind.STOCK)
    opened = PurchasePage(found, history_asked(request, found), new_key)
    do = request.GET.get(DO)
    if request.method == "GET" and do == FIND and asks_for_a_part(request):
        return _products(request, opened)
    saved = saved_record(request.workshop, request.branch, Purchase, new_key)
    if saved is not None and saved.shop_id != found.pk:
        raise Http404
    if request.method == "GET":
        if saved is not None:
            return redirect(_purchase_address(request, saved, that_shows(opened.asked, saved)))
        if not found.is_active:
            return shop_is_off(request, found, Behind(found, opened.asked))
        if was_deleted(request.workshop, request.branch, new_key, Purchase):
            # Back to a page whose purchase was deleted since: its key is used, so it opens under a
            # new one, and nothing typed there is lost.
            opened = replace(opened, key=uuid.uuid7())
        products = usual_products(request.workshop, request.branch, found)
        rows = _goods_rows(request, found, [(uuid.uuid7(), product.pk) for product in products])
        return _purchase_page(request, opened, PurchaseForm(rows=rows))
    form = _purchase_form(request, opened)
    if do is not None:
        return _as_it_is_typed(request, opened, form, do)
    used = saved is not None or was_deleted(request.workshop, request.branch, new_key, Purchase)
    if not used and not found.is_active:
        return shop_is_off(request, found, Behind(found, opened.asked))
    if form.is_valid():
        typed, answers = form.typed(), form.answers()
        if answers.saves_nothing and not used:
            return _typed_wrong(request, opened, form)
        try:
            purchase = services.add_purchase(
                request.workshop, request.branch, key, new_key, request.user, typed, answers
            )
        except Asks as asks:
            return _asked(request, opened, form, asks.check.questions, answers)
        except KeyUsed:
            return _purchase_key_used(request, opened)
        except ShopTurnedOff as refused:
            return shop_is_off(request, refused.shop, Behind(refused.shop, opened.asked))
        except ProductTurnedOff as refused:
            form.refuse_product(refused.product, product_is_off_words(refused.product))
        except ValidationError as refused:
            form.refuse(refused)
        else:
            words = {"total": floatformat(purchase.total, "-2g"), "shop": found.name}
            said = [_("Purchase of %(total)s from %(shop)s saved.") % words]
            numbers = numbers_after(request.workshop, request.branch, purchase)
            said += [one.words for one in numbers]
            figures = purchase.figures
            after = {"car_parts": figures.car_parts, "given_back": figures.given_back}
            # Last year's bill typed in January shows too: the page opens on this year (STOCK-17).
            shown = replace(opened, asked=that_shows(opened.asked, purchase))
            return _purchase_saved(request, shown, purchase, said, {}, after)
    if used:
        return _purchase_key_used(request, opened)
    return _refused(request, opened, form)


@page("stock_purchases", "suppliers.save_purchase", also="inventory.save_goods")
@require_http_methods(["GET", "POST"])
def change_purchase(request, key, change_key):
    """Changes a purchase on the same kind of page, never its shop (STOCK-28, STOCK-57). The address
    holds the change's own key, so a double tap keeps one change (STOCK-29)."""
    behind = behind_of(request)
    purchase = saved_record(request.workshop, request.branch, Purchase, key)
    if purchase is None:
        return gone(request, Purchase, key, behind)
    shop = purchase.shop
    opened = PurchasePage(shop, history_asked(request, shop), change_key, purchase)
    if not shop.is_active:
        return shop_is_off(request, shop, Behind(shop, opened.asked))
    do = request.GET.get(DO)
    if request.method == "GET" and do == FIND and asks_for_a_part(request):
        return _products(request, opened)
    if request.method == "GET":
        if kept_change(request.workshop, request.branch, change_key) is not None:
            # Back to a page that was saved: its key is used, so it opens under a new one.
            opened = replace(opened, key=uuid.uuid7())
        return _change_page(request, opened)
    lines = lines_of(request.workshop, request.branch, purchase)
    form = _purchase_form(request, opened, lines)
    if do is not None:
        return _as_it_is_typed(request, opened, form, do, lines)
    kept = kept_change(request.workshop, request.branch, change_key)
    if form.is_valid():
        typed, answers = form.typed(), form.answers()
        if answers.saves_nothing and kept is None:
            return _typed_wrong(request, opened, form, lines)
        try:
            saved = services.change_purchase(
                request.workshop,
                request.branch,
                key,
                change_key,
                request.user,
                typed=typed,
                changed=form.changed(),
                opened=request.POST.get("opened", ""),
                answers=answers,
                reason=form.why,
            )
        except Http404:
            return gone(request, Purchase, key, Behind(shop, opened.asked))
        except Asks as asks:
            return _asked(request, opened, form, asks.check.questions, answers, lines)
        except PurchaseChanged:
            return _change_page(request, opened, reason=form.why)
        except ShopTurnedOff as refused:
            return shop_is_off(request, refused.shop, Behind(shop, opened.asked))
        except ProductTurnedOff as refused:
            form.refuse_product(refused.product, product_is_off_words(refused.product))
        except ValidationError as refused:
            form.refuse(refused)
        else:
            kept = kept_change(request.workshop, request.branch, change_key)
            if not form.changed() and kept is None:
                # Nothing was typed, or a question was answered as the purchase has it already.
                nothing_changed(request)
                return redirect(_purchase_address(request, saved, opened.asked))
            words = {"total": floatformat(saved.total, "-2g"), "shop": shop.name}
            said, before, after = (
                [_("Purchase of %(total)s from %(shop)s updated.") % words],
                {},
                {},
            )
            if kept is not None:
                # Only what this change moved, and the same for a double tap.
                before, after = figures_before(kept), figures_after(kept)
                rows = {row.id: row.product.pk for row in form.rows}
                place = request.workshop, request.branch
                numbers = numbers_after_change(*place, saved, kept, rows)
                said += [one.words for one in numbers]
            # A new date may be out of the period that the shop's page was left on (STOCK-17).
            shown = replace(opened, asked=that_shows(opened.asked, saved))
            return _purchase_saved(request, shown, saved, said, before, after)
    if kept is not None:
        # Its key is used, so nothing more is saved under it, whatever is wrong on it now.
        return _change_page(request, opened, reason=form.why)
    return _refused(request, opened, form, lines)


@page("stock_shop_ledgers", "suppliers.see_shops")
@require_GET
def purchase(request, key):
    """Opens a purchase, from a product's page: its shop's page, in a period that holds it, at its
    row (STOCK-13)."""
    found = saved_record(request.workshop, request.branch, Purchase, key)
    if found is None:
        raise Http404
    asked = that_shows(history_asked(request, found.shop), found)
    return redirect(_purchase_address(request, found, asked))


@page("stock_purchases", "inventory.save_product", also="suppliers.save_purchase")
@require_http_methods(["GET", "POST"])
def new_product_of_purchase(request, key, new_key):
    """Adds a product that the search on a purchase's page did not find, on a card over that page,
    with the Stock list's own rules, and gives it a row there (STOCK-6, STOCK-22). Nothing typed on
    the purchase is lost. Its send brings the page's rows with it, because its product may be there
    already. The card is asked for by the page's script; with none, the Stock list is where a
    product is added. On a purchase's change its address names that purchase."""
    shop = shop_of(request.workshop, key, kind=ShopKind.STOCK)
    if not asks_for_a_part(request):
        return redirect("inventory:stock_list")
    saved = saved_product(request.workshop, new_key)
    if request.method == "GET":
        found = {"name": kept_as_typed(request.GET.get(FIND, ""))}
        form = product_form(request.user, initial=found)
        # The same link opened in a tab of its own may have saved its product already.
        return _product_card(request, key, uuid.uuid7() if saved else new_key, form)
    # Yes, it is the same product as the one the card named: that one gets the row.
    if (use := key_sent(request.POST, "use")) is not None:
        changed = key_sent(request.GET, CHANGED)
        return _its_row(request, shop, product_of(request.workshop, use), changed)
    form = product_form(request.user, request.POST)
    if saved is not None:
        # First, as on the Stock list: a double tap gets the answer of the first send. Anything else
        # was not saved, and the card says so, under a new key.
        if form.holds(saved):
            return _its_row(request, shop, saved)
        form.add_error(None, FORM_USED)
        return _product_card(request, key, uuid.uuid7(), form)
    same_name = None
    if form.is_valid():
        try:
            product = add_product(
                request.workshop,
                new_key,
                request.user,
                **form.cleaned_data,
                another=key_sent(request.POST, "another"),
            )
        except SameName as asked:
            same_name = asked.product
            point_at_the_question(form)
        except ValidationError as refused:
            refuse(form, refused)
        else:
            return _its_row(request, shop, product)
    point_at_the_problem(form)
    return _product_card(request, key, new_key, form, same_name)


def _product_card(request, shop_key, new_key, form, same_name=None):
    """New product's card, whose next send saves under `new_key`."""
    keys = {"key": shop_key, "new_key": new_key}
    address = reverse("suppliers:new_product_of_purchase", kwargs=keys)
    if changed := key_sent(request.GET, CHANGED):
        address += f"?{urlencode({CHANGED: changed})}"
    context = {
        "form": form,
        "same_name": same_name,
        "categories": categories_with_products(request.workshop),
        "card_address": address,
    }
    return render(request, "suppliers/_new_product.html", context)


@dataclass(frozen=True)
class PurchasePage:
    """Where New purchase's page stands, or a purchase's change: its shop, that shop's page as it
    was left, the key its send saves under, and the purchase that is changed, if any."""

    shop: Shop
    asked: HistoryAsk
    key: uuid.UUID
    purchase: Purchase | None = None

    def _address(self, **more):
        """Its own address, with the shop's page as it was left, so every answer comes back to that,
        also the one that says the purchase is gone (SHOP-38, SHOP-82)."""
        if self.purchase is None:
            name, own = "new_purchase", {"key": self.shop.pk, "new_key": self.key}
        else:
            name, own = "change_purchase", {"key": self.purchase.pk, "change_key": self.key}
        behind = {BACK: self.shop.pk} if self.purchase else {}
        query = urlencode(behind | self.asked.keys | more)
        address = reverse(f"suppliers:{name}", kwargs=own)
        return f"{address}?{query}" if query else address

    @property
    def send_address(self):
        """Where the page is sent to be saved."""
        return self._address()

    @property
    def read_address(self):
        """Where its script asks for the figures, as they are typed."""
        return self._address(**{DO: READ})

    @property
    def left_address(self):
        """Where its script asks what is left, as the card's GST is typed."""
        return self._address(**{DO: READ_LEFT})

    @property
    def find_address(self):
        """Where a product is looked for, by its script, or with no script with all that is
        typed."""
        return self._address(**{DO: FIND})

    @property
    def add_address(self):
        """Where a product that was found gets its row, the same two ways."""
        return self._address(**{DO: ADD})

    @property
    def back_address(self):
        return page_of(self.shop) + self.asked.query

    @property
    def delete_address(self):
        """The question that deletes the purchase, over its shop's page."""
        keys = {"key": self.purchase.pk, "change_key": uuid.uuid7()}
        address = reverse("suppliers:delete_purchase", kwargs=keys)
        return address + Behind(self.shop, self.asked).card_query


def _purchase_form(request, opened, lines=(), pairs=None):
    """The form of what a purchase's page sent, on the rows it sent, or on `pairs` with one more.
    The boxes of the card count only when the card itself sent them, or asks about them: closed, it
    stays in the page and says nothing (STOCK-37)."""
    data, do = request.POST, request.GET.get(DO)
    pairs = rows_sent(data) if pairs is None else pairs
    return PurchaseForm(
        data,
        rows=_goods_rows(request, opened.shop, pairs, lines, but=opened.purchase),
        purchase=opened.purchase,
        answers_card="answered" in data or do == READ_LEFT,
    )


def _refused(request, opened, form, lines=()):
    """The page again, with what cannot be saved said beside its box. When those boxes are all on
    the card, like a GST nobody can read, the card comes back too (STOCK-24, STOCK-28), unless it
    was answered that something is typed wrong, which needs no other answer (STOCK-37)."""
    if form.answers_card and form.errors and not set(form.errors) - set(CARD_BOXES):
        answers = form.answers()
        if answers.saves_nothing:
            return _typed_wrong(request, opened, form, lines)
        asked = _questions(request, opened, form.typed(), answers, lines)
        return _asked(request, opened, form, asked, answers, lines)
    return _purchase_page(request, opened, form, lines=lines, is_tried=True)


def _asked(request, opened, form, questions, answers, lines=()):
    """The page again, because its save has something to ask (STOCK-37). What it asks at its own
    places comes first, and the card about the total only once those are answered, or it would lie
    over them."""
    is_card_next = questions.left is not None and not questions.open_on_the_page
    if is_card_next:
        point_at_the_problem(form)
    card = questions if is_card_next else None
    return _purchase_page(
        request, opened, form, lines=lines, card=card, answers=answers, is_tried=True
    )


def _typed_wrong(request, opened, form, lines=()):
    """The page again after the card was answered that something is typed wrong: nothing is saved,
    and the total has the keyboard (STOCK-24)."""
    messages.info(request, _("Nothing is saved yet. Check each amount and the total."))
    form.fields["total"].widget.attrs["autofocus"] = True
    return _purchase_page(request, opened, form, lines=lines)


def _questions(request, opened, typed, answers, lines=()):
    """All that a save of this would have to ask, as it stands now (STOCK-37)."""
    return check_purchase(
        request.workshop,
        request.branch,
        opened.shop,
        typed,
        answers,
        purchase=opened.purchase,
        lines=lines,
    ).questions


def _goods_rows(request, shop, pairs, lines=(), *, but=None):
    """The rows of a purchase's page from their ids and their products' keys (STOCK-22): a saved
    line's row has that line, and each has the last bill that had its product, of any shop
    (STOCK-23) and of this one (STOCK-63), but never the purchase that is being changed, or its
    key."""
    saved = {line.pk: line for line in lines}
    keys = [saved[row].product.pk if row in saved else product for row, product in pairs]
    products = {one.pk: one for one in products_by_key(request.workshop, list(dict.fromkeys(keys)))}
    here = last_bills(request.workshop, request.branch, products, shop=shop, but=but)
    last = last_bills(request.workshop, request.branch, products, but=but)
    return [
        GoodsRow(row, products[key], saved.get(row), last.get(key), here.get(key))
        for (row, _product), key in zip(pairs, keys, strict=True)
        if key in products
    ]


def _change_page(request, opened, *, reason=None):
    """A purchase's change as it opens, on the purchase as it is now. With a `reason`, it opens
    again because someone else changed the money first, under a new key, with the reason as it was
    typed (STOCK-29)."""
    changed_first = reason is not None
    if changed_first:
        key = opened.purchase.pk
        purchase = saved_record(request.workshop, request.branch, Purchase, key)
        if purchase is None:
            return gone(request, Purchase, key, Behind(opened.shop, opened.asked))
        opened = replace(opened, key=uuid.uuid7(), purchase=purchase)
    lines = lines_of(request.workshop, request.branch, opened.purchase)
    pairs = [(line.pk, line.product.pk) for line in lines]
    rows = _goods_rows(request, opened.shop, pairs, lines, but=opened.purchase)
    form = PurchaseForm(rows=rows, purchase=opened.purchase, initial={"reason": reason or ""})
    return _purchase_page(request, opened, form, lines=lines, changed_first=changed_first)


def _purchase_page(
    request,
    opened,
    form,
    *,
    lines=(),
    card=None,
    answers=NO_ANSWERS,
    is_tried=False,
    changed_first=False,
    search="",
    found=None,
):
    """New purchase's page, or a purchase's change: what the bill prints at its top, the rows, the
    search for another product, and the foot with the total, as the server works it out. `is_tried`
    says that it comes back unsaved, so it says all that it still needs, with the keyboard at the
    first; and `card` are the questions whose one about the total stands on a card over it
    (STOCK-37)."""
    if card is not None:
        gst = card.left.gst
        form.open_on_card("gst", floatformat(gst, "-2u") if gst else "")
    # The question that was opened again is about a saved purchase, so why it changes is asked on
    # the card itself (STOCK-28).
    why_on_card = card is not None and answers.reopened
    if why_on_card:
        form.open_on_card("card_reason", form.data.get("reason", ""))
    says = _as_typed(request, opened, form, lines, is_tried=is_tried, why_on_card=why_on_card)
    if is_tried and card is None:
        says["starts_at"] = _start_at(form, says["needs"])
    # A purchase's change lists its own lines, so only a new one says where its rows come from.
    is_new, place = opened.purchase is None, (request.workshop, request.branch, opened.shop)
    is_listed = is_new and has_usual_products(*place)
    context = {
        "opened": opened,
        "shop": opened.shop,
        "is_listed": is_listed,
        "brought_nothing": is_new and not is_listed and brought_nothing_lately(*place),
        "stamp": purchase_stamp(opened.purchase, lines) if opened.purchase else "",
        "form": form,
        "questions": card,
        "answers": answers,
        # An answer is missing, or it was for a card that says something else by now.
        "unanswered": "answered" in request.POST and not form.errors,
        "why_on_card": why_on_card,
        "changed_first": changed_first,
        "search": search,
        "found": found,
        "new_product_key": uuid.uuid7(),
        "own_tab": SHOP_PAGES[ShopKind.STOCK].shops,
        **says,
    }
    if form.is_bound and opened.purchase is not None and "opened" in request.POST:
        # What the page opened with, not what is saved now, so a later send still tells the two
        # apart (STOCK-29).
        context["stamp"] = request.POST["opened"]
    return render(request, "suppliers/purchase.html", context)


def _as_typed(request, opened, form, lines, *, is_tried=False, why_on_card=False):
    """What the page says as it is typed: a bill that is here already, its rows with their prices
    and what a count asks of each, the line under the total, and for a new purchase what was to pay
    before it (STOCK-11, STOCK-23, STOCK-36, STOCK-59, STOCK-60). Once it was tried, also all that
    it still needs (STOCK-37), but for why it changes while a card over it asks that itself."""
    purchase, place = opened.purchase, (request.workshop, request.branch, opened.shop)
    if form.is_bound:
        form.is_valid()
    bill, typed = form.typed_so_far(), form.typed_rows()
    rows = [line for _row, line in typed]
    reading = read_bill(*place, rows, bill.total, purchase=purchase, saved=lines)
    prices = {row.id: price for (row, _line), price in zip(typed, reading.prices, strict=True)}
    answers = form.answers()
    asked = ask_on_the_page(*place, bill, answers, purchase=purchase, lines=lines)
    before = None
    if purchase is None:
        before = money_up_to(*place, bill.bill_date or timezone.localdate())
    asks_why = False
    if form.is_bound:
        products = list(dict.fromkeys(row.product for row in form.rows))
        saved = {"purchase": purchase, "lines": lines}
        if purchase is not None:
            saved["changed"] = form.changed()
        for one in services.turned_off_goods(
            request.workshop, request.branch, bill, answers, products, **saved
        ):
            form.refuse_product(one, product_is_off_words(one))
    if purchase is not None and form.is_bound:
        moves_goods = any(one.moves_goods for one in asked.counts)
        asks_why = moves_goods or bool(form.changed() & MONEY_OF_A_PURCHASE)
    is_why_asked_here = is_tried and asks_why and not why_on_card
    if is_why_asked_here and "reason" not in form.errors and not form.why:
        form.add_error("reason", WHY_PURCHASE_CHANGES)
    goods = form.goods(prices, asked.counts)
    return {
        "opened": opened,
        "purchase": purchase,
        "form": form,
        "goods": goods,
        "reading": reading,
        "twin": asked.twin,
        # For as long as the bill it was set for is not found (STOCK-37).
        "tick_kept": answers.another if asked.twin is None else None,
        "months_back": months_back(bill, purchase),
        "before": before,
        "asks_why": asks_why,
        "is_tried": is_tried,
        "needs": _needs(form, goods, asked) if is_tried else [],
    }


#: Where a page that came back starts when that is no box of its form: at the bill that is here
#: already, or in the search, while it has no row yet.
AT_THE_TWIN, AT_THE_SEARCH = "twin", "search"


def _needs(form, goods, asked):
    """All that a page still needs before it can be saved, in the page's own order, so its button
    says how many there are, and the first has the keyboard (STOCK-37): the name of a wrong box, one
    for each row; AT_THE_TWIN or AT_THE_SEARCH; or the product whose count asks."""
    found = [box for box in ("bill_number", "bill_date") if box in form.errors]
    if asked.twin is not None and not asked.twin.is_another:
        found.append(AT_THE_TWIN)
    for _row, quantity, amount, _said, question, _kept in goods:
        found += [box.name for box in (quantity, amount) if box.errors][:1]
        if question is not None and question.is_open:
            found.append(question.product.pk)
    if form.non_field_errors():
        # Something of the products as a whole, like none typed.
        found.append(goods[0][1].name if goods else AT_THE_SEARCH)
    return found + [box for box in ("total", "reason") if box in form.errors]


def _start_at(form, needs):
    """Gives the keyboard to the first thing a page needs, which brings it into view: a box of its
    form, or what the template then starts at, like a question."""
    first = next(iter(needs), None)
    point_at_the_question(form)
    if first in form.fields:
        form.fields[first].widget.attrs["autofocus"] = True
    return first


def _as_it_is_typed(request, opened, form, do, lines=()):
    """An ask from inside the page with all that is typed, which saves nothing. The script asks for
    the figures, and for the row of a product that was found; with no script the page comes back
    whole, with what was found, or with the keyboard in that row."""
    if do == READ and asks_for_a_part(request):
        context = _as_typed(request, opened, form, lines, is_tried=TRIED in request.POST)
        return render(request, "suppliers/_purchase_read.html", context)
    if do == READ_LEFT and asks_for_a_part(request):
        return _left_again(request, opened, form, lines)
    if do == ADD:
        product = product_of(request.workshop, key_sent(request.POST, ADD))
        if asks_for_a_part(request):
            changed = opened.purchase.pk if opened.purchase else None
            return _its_row(request, opened.shop, product, changed)
        pairs, place = rows_with(request.POST, product.pk)
        form = _purchase_form(request, opened, lines, pairs)
        box = quantity_box(pairs[place][0])
        form.fields[box].widget.attrs["autofocus"] = True
        return _purchase_page(request, opened, _not_judged_yet(form), lines=lines)
    search = _search(request.POST)
    found = products_found(request.workshop, search, FOUND_MOST)
    return _purchase_page(
        request, opened, _not_judged_yet(form), lines=lines, search=search, found=found
    )


def _not_judged_yet(form):
    """The same form with nothing said about its boxes: a person who looks for a product is not done
    typing."""
    form.is_valid()
    form.errors.clear()
    return form


def _left_again(request, opened, form, lines):
    """What the question about the total says once its GST is typed: how much is left now, and the
    answers that fit (STOCK-24). While a box cannot be read, the card stays as it is."""
    questions = None
    if form.is_valid():
        answers = replace(
            form.answers(),
            gst=form.cleaned_data.get("gst"),
            why=request.POST.get("why", ""),
        )
        questions = _questions(request, opened, form.typed(), answers, lines)
    if questions is None or questions.left is None:
        return HttpResponse(status=204)
    context = {"questions": questions, "answers": answers}
    return render(request, "suppliers/_left_again.html", context)


def _search(data):
    """What was typed in the product search, no longer than the Stock list's search takes: nothing
    longer could be found, and looking for it would hold the server (STOCK-22, STOCK-53)."""
    return data.get(FIND, "")[: StockSearchForm.longest]


def _products(request, opened):
    """What the page's script asks as a person types in the search: the products it finds."""
    search = _search(request.GET)
    context = {
        "opened": opened,
        "shop": opened.shop,
        "search": search,
        "found": products_found(request.workshop, search, FOUND_MOST),
        "new_product_key": uuid.uuid7(),
    }
    return render(request, "suppliers/_products_found.html", context)


def _its_row(request, shop, product, changed=None):
    """The row a product that was found, or just added, gets among those the page sent (STOCK-22).
    One that is there and still empty is not drawn again, because someone may type in it meanwhile;
    a new one comes right after the row before it. Either way its quantity then has the keyboard.
    `changed` is the key of the purchase that a change's page is about: it is not its own last bill
    (STOCK-23)."""
    sent = rows_sent(request.POST)
    pairs, place = rows_with(request.POST, product.pk)
    context = {}
    if len(pairs) > len(sent):
        rows = _goods_rows(request, shop, [pairs[place]], but=changed)
        form = PurchaseForm(rows=rows)
        context = {"goods": form.goods(), "after": pairs[place - 1][0] if place else None}
    answer = render(request, "suppliers/_row_added.html", context)
    box = PURCHASE_IDS % quantity_box(pairs[place][0])
    answer.headers["HX-Trigger"] = json.dumps({ROW_READY: {"target": f"#{box}"}})
    return answer


def _purchase_saved(request, opened, purchase, said, before, after):
    """The shop's page at the saved purchase, with its notice, for the first send and for a double
    tap alike: `said` are its sentences. What its bill has that is typed somewhere else is said too,
    from its figures `before` this save and `after` it (STOCK-24)."""
    messages.success(request, " ".join(said))
    left_to_do = _left_elsewhere(before, after)
    for one in left_to_do:
        messages.info(request, one)
    address = _purchase_address(request, purchase, opened.asked)
    if len(said) > 1 or left_to_do:
        # More to read than that it is saved: the page opens at its notices, because the purchase
        # may stand a screen below them (STOCK-48).
        address = address.partition("#")[0]
    return redirect(address)


def _left_elsewhere(before, after):
    """What a save leaves to do somewhere else, in words (STOCK-24): the parts for a car to type in
    Spare shops, or the goods given back to take off their own purchase. A change of one says what
    it was and what it is, because it may be typed there already."""
    said = []
    for figure, first, again in (
        (
            "car_parts",
            _("Now type the parts for a car in Spare shops: %(now)s."),
            _(
                "The parts for a car on this bill were %(was)s, and are %(now)s now. Check them in "
                "Spare shops."
            ),
        ),
        (
            "given_back",
            _(
                "Now change the purchase the goods given back came with: fewer of them, and "
                "%(now)s less in its total."
            ),
            _(
                "The goods given back on this bill were %(was)s, and are %(now)s now. Check the "
                "purchase they came with."
            ),
        ),
    ):
        was, now = before.get(figure) or 0, after.get(figure) or 0
        words = {"was": floatformat(was, "-2g"), "now": floatformat(now, "-2g")}
        if was:
            said.append(again % words)
        elif now:
            said.append(first % words)
    return said


def _purchase_key_used(request, opened):
    """An old page sent again, like one brought back by Back: it saved a purchase already, or that
    one was deleted since, so nothing more is saved and the page says so (STOCK-29)."""
    messages.warning(
        request,
        _(
            "Nothing was saved, because this page had already saved a purchase. Look for it here, "
            "then type this one on New purchase again if it is not there."
        ),
    )
    return redirect(page_of(opened.shop) + for_all_time(opened.asked).query)


def _purchase_address(request, purchase, asked):
    """Its shop's page at this purchase, open and lit, on the page of the history that holds it
    (SHOP-38, STOCK-17)."""
    asked = asked_with_purchase(request.workshop, request.branch, purchase.shop, asked, purchase)
    return f"{page_of(purchase.shop)}{asked.query}#purchase-{purchase.pk}"
