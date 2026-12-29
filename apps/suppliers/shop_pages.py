"""What the pages of a shop share (ADR-0005): where each page is, what a shop's page shows as its
address asks, the page a card opened over, and what a page says when a record or its shop is no
longer as the person saw it.
"""

import uuid
from dataclasses import dataclass
from urllib.parse import urlencode

from django.contrib import messages
from django.http import Http404
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.audit.selectors import kept_delete
from apps.core.forms import PeriodForm
from apps.core.htmx import whole_page_to
from apps.core.pages import PAGE, page_number
from apps.core.periods import PERIOD, Period
from apps.suppliers.models import Shop, ShopKind
from apps.suppliers.selectors import (
    SEEN_BY,
    SHOP_FIRST_PERIOD,
    SHOP_PERIODS,
    HistoryAsk,
    SeenBy,
    saved_shop,
)

#: The name a card gives the shop's page it opened over, in its address (SHOP-38). With no such
#: shop, it opened over Parts in hand.
BACK = "back"


@dataclass(frozen=True)
class ShopPages:
    """The pages of one kind of shop, by their names in urls.py: the two lists share their templates
    and what each page does, and every link stays on its own list (SHOP-2, STOCK-15), but the one to
    the same shop's other account (STOCK-16)."""

    shops: str
    new: str
    shop: str
    edit: str
    turn_off: str
    turn_on: str
    pay: str
    what_is_left: str
    payments: str
    delete_payment: str
    statement: str
    statement_pdf: str


SHOP_PAGES = {
    ShopKind.SPARE: ShopPages(
        shops="suppliers:spare_shops",
        new="suppliers:new_shop",
        shop="suppliers:shop",
        edit="suppliers:edit_shop",
        turn_off="suppliers:turn_off_shop",
        turn_on="suppliers:turn_on_shop",
        pay="suppliers:pay_shop",
        what_is_left="suppliers:what_is_left",
        payments="suppliers:payments",
        delete_payment="suppliers:delete_payment",
        statement="suppliers:statement",
        statement_pdf="suppliers:statement_pdf",
    ),
    ShopKind.STOCK: ShopPages(
        shops="suppliers:stock_shops",
        new="suppliers:new_stock_shop",
        shop="suppliers:stock_shop",
        edit="suppliers:edit_stock_shop",
        turn_off="suppliers:turn_off_stock_shop",
        turn_on="suppliers:turn_on_stock_shop",
        pay="suppliers:pay_stock_shop",
        what_is_left="suppliers:stock_shop_what_is_left",
        payments="suppliers:stock_shop_payments",
        delete_payment="suppliers:delete_stock_payment",
        statement="suppliers:stock_shop_statement",
        statement_pdf="suppliers:stock_shop_statement_pdf",
    ),
}


def page_of(shop):
    return reverse(SHOP_PAGES[shop.kind].shop, kwargs={"key": shop.pk})


def history_asked(request, shop=None):
    """What a shop's page shows of its history, as its address asks: anything it cannot read
    shows what the page opens on (SHOP-28, SHOP-45, PERIOD-9). Only a spare shop's has the switch
    between two days: goods for the shelf have the day they came alone (STOCK-17)."""
    form = PeriodForm(request.GET, offered=SHOP_PERIODS, first_period=SHOP_FIRST_PERIOD)
    seen_by = request.GET.get(SEEN_BY)
    switches = seen_by in SeenBy.values and (shop is None or shop.kind == ShopKind.SPARE)
    return HistoryAsk(
        chosen=form.chosen(),
        seen_by=seen_by if switches else SeenBy.ORDERED,
        page=page_number(request.GET.get(PAGE)),
    )


def for_all_time(asked):
    """The same history for all time, on its first page."""
    form = PeriodForm(
        {PERIOD: Period.ALL_TIME.value}, offered=SHOP_PERIODS, first_period=SHOP_FIRST_PERIOD
    )
    return HistoryAsk(form.chosen(), asked.seen_by)


def that_shows(asked, record):
    """The shop's history as it was asked when its period holds the day of this purchase or payment,
    else for all time: so a page that sends a person to one, or has just saved it, always shows it
    (STOCK-13, STOCK-17, STOCK-36, SHOP-54)."""
    chosen = asked.chosen
    holds = chosen.first is None or chosen.first <= record.day <= chosen.last
    return asked if holds else for_all_time(asked)


@dataclass(frozen=True)
class Behind:
    """The page a card opened over, and goes back to (SHOP-38): a shop's page with its period, day
    and page, or Parts in hand when there is no shop."""

    shop: Shop | None = None
    asked: HistoryAsk | None = None

    @property
    def address(self):
        if self.shop is None:
            return reverse("suppliers:parts_in_hand")
        return page_of(self.shop) + self.asked.query

    @property
    def card_query(self):
        """What a card's own address holds, so it comes back here."""
        if self.shop is None:
            return ""
        return f"?{urlencode({BACK: self.shop.pk} | self.asked.keys)}"


def behind_of(request):
    """The page this card opened over, from its address. Anything else is Parts in hand, so an
    address typed by hand leads nowhere but to these two pages."""
    try:
        key = uuid.UUID(request.GET.get(BACK, ""))
    except ValueError:
        return Behind()
    shop = saved_shop(request.workshop, key)
    return Behind(shop, history_asked(request, shop)) if shop is not None else Behind()


def turned_off_words(shop):
    """A card that was open while someone turned the shop off saves nothing (SHOP-12)."""
    return _("Nothing was saved, because %(name)s is turned off.") % {"name": shop.name}


def nothing_changed(request):
    messages.info(request, _("Nothing changed, so nothing was saved."))


#: What a page says about a record that someone deleted while its card was open (SHOP-82): on a
#: save, and when the card is only asked for.
DELETED_FIRST = gettext_lazy("%(record)s was deleted by %(who)s on %(when)s, so nothing was saved.")
DELETED_ALREADY = gettext_lazy("%(record)s is deleted already, by %(who)s on %(when)s.")


def gone(request, model, key, behind):
    """A card for a part, a payment, a discount or a purchase that someone deleted meanwhile: the
    page says who deleted it, and when (SHOP-82). Any other key is not found (ROLE-10)."""
    kept = kept_delete(request.workshop, request.branch, model.CHANGED_AS, key)
    if kept is None:
        raise Http404
    words = DELETED_FIRST if request.method == "POST" else DELETED_ALREADY
    messages.warning(
        request,
        words
        % {
            "record": kept.label,
            "who": kept.by.shown_name(),
            "when": date_format(timezone.localtime(kept.at), "DATETIME_FORMAT"),
        },
    )
    return whole_page_to(request, behind.address)


def shop_is_off(request, shop, behind):
    """A card for a shop that is turned off changes nothing (SHOP-12): a send from a card opened
    before it was turned off, or a link on a page as old."""
    if request.method == "POST":
        messages.warning(request, turned_off_words(shop))
    else:
        messages.warning(
            request,
            _("%(name)s is turned off. Turn it on first, to change anything on it.")
            % {"name": shop.name},
        )
    return whole_page_to(request, behind.address)


def product_is_off_words(product):
    return _("%(name)s is turned off. Turn it on first, on its own page.") % {"name": product.name}
