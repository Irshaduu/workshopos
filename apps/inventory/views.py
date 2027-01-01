"""Pages of inventory: thin, from the request to a form, a service and the answer (ADR-0005).

Three pages: the Stock list, a product's page with its stock history, and Count history. A GET on an
address that saves shows the page it belongs to, with its card open when it has one: so a card works
with no script (docs/DESIGN.md), and a session that ended while someone saved comes back to a real
page (SIGN-38).
"""

import uuid
from dataclasses import dataclass

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.template.defaultfilters import floatformat
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from django.views.decorators.http import require_GET, require_http_methods

from apps.accounts.decorators import page
from apps.core.forms import (
    key_sent,
    old_form_change_words,
    old_form_words,
    point_at_the_problem,
    point_at_the_question,
    refuse,
)
from apps.core.htmx import asks_for_a_part
from apps.core.pages import PAGE, SEARCH, list_query, page_number
from apps.inventory import services
from apps.inventory.forms import (
    CategoryForm,
    CountForm,
    ProductForm,
    StockSearchForm,
    product_form,
)
from apps.inventory.models import Product, with_unit
from apps.inventory.selectors import (
    SHOW,
    CountLook,
    Prices,
    categories_offered,
    count_history_for,
    count_was_saved,
    has_moved,
    list_page_of,
    look_at,
    product_of,
    saved_product,
    shelf_of,
    stock_history_of,
    stock_list_for,
)
from apps.inventory.services import (
    CategoryThere,
    NumberMoved,
    PriceMoved,
    ProductTurnedOff,
    SameName,
    StillOnTheShelf,
)
from apps.workshops.services import KeyUsed

STOCK_LIST = "inventory:stock_list"


def _sees_cost(request):
    """Whether this person may see what a product costs (STOCK-34)."""
    return request.user.has_perm("inventory.see_cost")


def _sees_prices(request):
    """Whether they may see the selling price beside it too, as Cost went up and what is left on
    each one say both (STOCK-34, STOCK-52)."""
    return _sees_cost(request) and request.user.has_perm("inventory.see_selling_price")


# ---------------------------------------------------------------------------------------
# The Stock list, New product and Change a category
# ---------------------------------------------------------------------------------------


@page("stock_list", "inventory.see_stock")
@require_GET
def stock_list(request):
    """The Stock list (STOCK-53). Its address keeps the chip or the search, and the page. An ask
    from inside the page, the search as it is typed, gets only the list under its head."""
    listing = _listed(request)
    if asks_for_a_part(request):
        answer = render(request, "inventory/stock_list.html#list_answer", {"listing": listing})
        answer["HX-Replace-Url"] = reverse(STOCK_LIST) + listing.query
        return answer
    return _list_page(request, listing)


@page("stock_list", "inventory.save_product")
@require_http_methods(["GET", "POST"])
def new_product(request, key):
    """Adds a product, once, and goes back to the list at its row (STOCK-6). A refused card opens
    again with what was typed, and so does one whose name looks like another product's, with its
    question (STOCK-3)."""
    # First, because the form's checks would refuse a repeat as a taken name.
    saved = saved_product(request.workshop, key)
    if saved is not None:
        return _repeat(request, saved) if request.method == "POST" else _to(saved)
    if request.method == "GET":
        card = ProductCard(product_form(request.user), key)
        return _list_page(request, new=card, new_open=True)
    form = product_form(request.user, request.POST)
    card = ProductCard(form, key)
    if form.is_valid():
        try:
            product = services.add_product(
                request.workshop,
                key,
                request.user,
                **form.cleaned_data,
                another=key_sent(request.POST, "another"),
            )
        except SameName as asked:
            card = ProductCard(form, key, same_name=asked.product)
            point_at_the_question(form)
        except ValidationError as refused:
            refuse(form, refused)
        else:
            return _added(request, product)
    point_at_the_problem(form)
    return _list_page(request, new=card, new_open=True)


@page("stock_list", "inventory.save_product")
@require_http_methods(["GET", "POST"])
def change_category(request):
    """Gives a category a new name, for every product in it, and asks before it moves them to one
    that has that name already (STOCK-2)."""
    if request.method == "GET":
        return _list_page(
            request, category=CategoryCard(_category_form(request)), category_open=True
        )
    form = _category_form(request, request.POST)
    card = CategoryCard(form)
    if form.is_valid():
        typed = form.cleaned_data
        try:
            category, count = services.change_category(
                request.workshop,
                typed["category"].pk,
                name=typed["name"],
                into=key_sent(request.POST, "into"),
            )
        except CategoryThere as asked:
            card = CategoryCard(form, into=asked.category, moving=asked.products)
        except ValidationError as refused:
            refuse(form, refused)
        else:
            said = ngettext(
                "%(count)d product is in %(name)s now.",
                "%(count)d products are in %(name)s now.",
                count,
            )
            messages.success(request, said % {"count": count, "name": category.name})
            return redirect(STOCK_LIST)
    point_at_the_problem(form)
    return _list_page(request, category=card, category_open=True)


@page("stock_list", "inventory.see_stock")
@require_GET
def category_names(request):
    """What the Category box of a product's card offers, as it is typed, or all of it with nothing
    typed, for every card that has the box (NAME-25, NAME-26)."""
    offered = categories_offered(request.workshop, request.GET.get("category", ""))
    return render(request, "inventory/_category_names.html", {"offered": offered})


@dataclass(frozen=True)
class ProductCard:
    """New product's card or Edit product's, and the product it asks about, when that one's name
    looks like the one typed (STOCK-3)."""

    form: ProductForm
    key: uuid.UUID
    same_name: Product | None = None


@dataclass(frozen=True)
class CategoryCard:
    """Change a category's card, and the category its products would move to, with how many they
    are, when the new name is there already (STOCK-2)."""

    form: CategoryForm
    into: object = None
    moving: int = 0


def _category_form(request, data=None):
    return CategoryForm(data, workshop=request.workshop)


def _listed(request):
    """The Stock list as its address asks. A search longer than its box takes is no search."""
    form = StockSearchForm(request.GET)
    return stock_list_for(
        request.workshop,
        request.branch,
        show=request.GET.get(SHOW, ""),
        search=form.cleaned_data[SEARCH] if form.is_valid() else "",
        page=page_number(request.GET.get(PAGE)),
        with_prices=_sees_prices(request),
    )


def _list_page(
    request, listing=None, *, new=None, new_open=False, category=None, category_open=False
):
    """The Stock list with its cards, New product and Change a category, for a role that may save a
    product."""
    listing = listing or _listed(request)
    category = category or CategoryCard(_category_form(request))
    context = {
        "listing": listing,
        "search_form": StockSearchForm(initial={SEARCH: listing.search}),
        "new": new or ProductCard(product_form(request.user), uuid.uuid7()),
        "new_open": new_open,
        "category": category,
        "category_open": category_open,
        # A card has an address of its own, so the page names the menu row it lights (ROLE-37).
        "own_tab": STOCK_LIST,
    }
    return render(request, "inventory/stock_list.html", context)


def _added(request, product):
    """The Stock list at the new product's row, lit, with its notice (STOCK-6)."""
    messages.success(request, _("%(name)s added.") % {"name": product.name})
    page = list_page_of(request.workshop, product)
    return redirect(f"{reverse(STOCK_LIST)}{list_query(page=page)}#product-{product.pk}")


def _repeat(request, saved):
    """A send whose key is already saved (STOCK-6). The same boxes are a double tap, and get the
    same answer. Anything else came from an old card, like a page brought back by Back, and was not
    saved, so the notice says so."""
    form = product_form(request.user, request.POST)
    if form.holds(saved):
        return _added(request, saved)
    name = form.cleaned_data.get("name", "")
    if name and name != saved.name:
        messages.warning(request, old_form_words(saved.name, name))
        return redirect(STOCK_LIST)
    messages.warning(request, old_form_change_words(saved.name))
    return _to(saved)


# ---------------------------------------------------------------------------------------
# A product's page
# ---------------------------------------------------------------------------------------


@page("stock_list", "inventory.see_stock")
@require_GET
def product(request, key):
    """A product's page, turned on or off: how many are on the shelf, its prices for a role that
    sees them (STOCK-51), and its stock history (STOCK-13)."""
    return _product_page(request, product_of(request.workshop, key))


@page("stock_list", "inventory.save_product")
@require_http_methods(["GET", "POST"])
def edit_product(request, key):
    """Changes a product: only what this person changed (STOCK-54). A refused card opens again with
    what was typed, and one whose new name looks like another product's asks first (STOCK-3)."""
    found = product_of(request.workshop, key)
    if request.method == "GET":
        return _product_page(request, found, edit_open=True)
    if not found.is_active:
        return _turned_off_first(request, found)
    form = _edit_form(request, found, request.POST)
    card = ProductCard(form, found.pk)
    if form.is_valid():
        changes = form.changes()
        if not changes:
            messages.info(request, _("Nothing changed, so nothing was saved."))
            return _to(found)
        try:
            changed = services.change_product(
                request.workshop,
                key,
                request.user,
                changes=changes,
                another=key_sent(request.POST, "another"),
            )
        except ProductTurnedOff as refused:
            return _turned_off_first(request, refused.product)
        except SameName as asked:
            card = ProductCard(form, found.pk, same_name=asked.product)
            point_at_the_question(form)
        except ValidationError as refused:
            refuse(form, refused)
        else:
            messages.success(request, _("%(name)s updated.") % {"name": changed.name})
            return _to(changed)
    point_at_the_problem(form)
    return _product_page(request, found, edit=card, edit_open=True)


@page("selling_price", "inventory.save_selling_price", also="inventory.see_cost")
@require_http_methods(["GET", "POST"])
def keep_selling_price(request, key):
    """Keeps the selling price as it is, which takes the mark Cost went up away (STOCK-52). It says
    what the price is now, so a double tap, or someone who changed it meanwhile, gets a true word
    too."""
    if request.method == "GET":
        return _product_page(request, product_of(request.workshop, key))
    try:
        kept = services.keep_selling_price(
            request.workshop,
            request.branch,
            key,
            request.user,
            seen=request.POST.get("seen", ""),
        )
    except ProductTurnedOff as refused:
        return _turned_off_first(request, refused.product)
    except PriceMoved:
        messages.warning(
            request,
            _("Nothing was saved, because its prices moved meanwhile. Look at them again."),
        )
        return redirect("inventory:product", key=key)
    if kept.selling_price is not None:
        words = {"name": kept.name, "price": floatformat(kept.selling_price, "-2g")}
        messages.success(request, _("The selling price of %(name)s stays %(price)s.") % words)
    return _to(kept)


@page("stock_list", "inventory.save_product")
@require_http_methods(["GET", "POST"])
def turn_off_product(request, key):
    """Turns a product off. It asks no question: Turn on undoes it, on the same page. While any is
    on a shelf, the page says so instead (STOCK-5)."""
    if request.method == "GET":
        return _product_page(request, product_of(request.workshop, key), turn_off_asked=True)
    try:
        turned = services.turn_off(request.workshop, key)
    except StillOnTheShelf as refused:
        found = product_of(request.workshop, key)
        return _product_page(request, found, still_there=refused.branches, turn_off_asked=True)
    messages.success(request, _("%(name)s turned off.") % {"name": turned.name})
    return _to(turned)


@page("stock_list", "inventory.save_product")
@require_http_methods(["GET", "POST"])
def turn_on_product(request, key):
    """Turns a product back on (STOCK-5)."""
    if request.method == "GET":
        return _product_page(request, product_of(request.workshop, key))
    turned = services.turn_on(request.workshop, key)
    messages.success(request, _("%(name)s turned on.") % {"name": turned.name})
    return _to(turned)


def _edit_form(request, found, data=None):
    # A send of a card that opened with the unit's box keeps it, though the product has moved since:
    # so a changed unit is refused beside its box, never dropped in silence (STOCK-4).
    sent_a_unit = data is not None and "unit" in data
    is_fixed = not sent_a_unit and has_moved(request.workshop, found)
    return product_form(
        request.user, data, product=found, unit_is_fixed=is_fixed, auto_id="edit-%s"
    )


def _to(found):
    return redirect("inventory:product", key=found.pk)


def _turned_off_first(request, found):
    """A card that was open while someone turned the product off saves nothing (STOCK-5)."""
    messages.warning(
        request,
        _("Nothing was saved, because %(name)s is turned off.") % {"name": found.name},
    )
    return _to(found)


@dataclass(frozen=True)
class CountCard:
    """The card that counts one product (STOCK-9): its box, the key its send is saved under, and
    what the number typed would change."""

    form: CountForm
    key: uuid.UUID
    look: CountLook | None = None


def _product_page(
    request,
    found,
    *,
    edit=None,
    edit_open=False,
    still_there=(),
    turn_off_asked=False,
    count=None,
    count_open=False,
):
    """A product's page: its number, what that says, its prices and its history, with the card that
    is open over it, if any: Edit product, why it was not turned off, or Count."""
    history = stock_history_of(
        request.workshop, request.branch, request.user, found, page_number(request.GET.get(PAGE))
    )
    # Nothing of a turned-off product changes until it is turned on (STOCK-5).
    if not found.is_active or not request.user.has_perm("inventory.save_product"):
        edit = None
    elif edit is None:
        edit = ProductCard(_edit_form(request, found), found.pk)
    if not found.is_active or not request.user.has_perm("inventory.count_stock"):
        count = None
    elif count is None:
        count = CountCard(CountForm(shelf=history.shelf), uuid.uuid7())
    context = {
        "product": found,
        "shelf": history.shelf,
        "prices": Prices(found.selling_price, history.cost_per_unit),
        "history": history,
        "page_address": reverse("inventory:product", kwargs={"key": found.pk}),
        "edit": edit,
        "edit_open": edit_open or edit is not None and edit.form.is_bound,
        # Why it stays on: this branch's shelf, or every one the service found.
        "still_there": still_there,
        "turn_off_asked": turn_off_asked,
        "count": count,
        "count_open": count_open or count is not None and count.form.is_bound,
        "own_tab": STOCK_LIST,
    }
    return render(request, "inventory/product.html", context)


# ---------------------------------------------------------------------------------------
# Counting (STOCK-9 to STOCK-12, STOCK-56, STOCK-58)
# ---------------------------------------------------------------------------------------


@page("count", "inventory.count_stock")
@require_http_methods(["GET", "POST"])
def count_product(request, key, count_key):
    """Counts a product, on a card over its page (STOCK-9). The card shows what the number typed
    would change, and asks why; a send with no reason for a count that differs comes back with
    both."""
    found = product_of(request.workshop, key)
    if not found.is_active:
        return _turned_off_first(request, found)
    if request.method == "GET":
        if count_was_saved(request.workshop, request.branch, count_key):
            return _to(found)
        return _product_page(request, found, count_open=True)
    shelf = shelf_of(request.workshop, request.branch, found)
    form = CountForm(request.POST, shelf=shelf)
    if form.is_valid():
        try:
            (counted,) = services.count_stock(
                request.workshop,
                request.branch,
                count_key,
                request.user,
                [form.typed()],
                reason=form.cleaned_data["reason"],
            )
        except KeyUsed:
            return _count_used(request, found)
        except ProductTurnedOff:
            return _turned_off_first(request, found)
        except NumberMoved:
            return _product_page(request, found, count=CountCard(form.count_again(), uuid.uuid7()))
        except ValidationError as refused:
            refuse(form, refused)
        else:
            messages.success(
                request,
                _("%(name)s counted: %(shown)s.")
                % {"name": found.name, "shown": with_unit(counted.quantity, found.unit)},
            )
            return _to(found)
    point_at_the_problem(form)
    card = CountCard(form, count_key, _count_look(request, shelf, form))
    return _product_page(request, found, count=card)


@page("count", "inventory.see_stock")
@require_GET
def count_difference(request, key):
    """What the number in a count's card would change, as it is typed, for the line under its box
    (STOCK-9). Nothing while it cannot be read: its own box says so when it is sent."""
    shelf = shelf_of(request.workshop, request.branch, product_of(request.workshop, key))
    look = _count_look(request, shelf, CountForm(request.GET, shelf=shelf))
    return render(request, "inventory/_difference.html", {"look": look})


def _count_look(request, shelf, form):
    """What this count would change, with what that is worth for a role that sees what a product
    costs (STOCK-9); None while its number cannot be read."""
    form.is_valid()
    counted = form.cleaned_data.get("counted")
    if counted is None:
        return None
    return look_at(request.workshop, request.branch, shelf, counted, with_cost=_sees_cost(request))


def _count_used(request, found):
    """An old card sent again, like one brought back by Back: its count was saved, and this one
    holds something else, so nothing more is saved and the page says so (STOCK-12)."""
    messages.warning(
        request,
        _(
            "Nothing was saved, because this page had already saved a count. If a number is still "
            "wrong, count it again."
        ),
    )
    return _to(found)


@page("count", "inventory.see_count_history")
@require_GET
def count_history(request):
    """Every count that was not what the system said, so the owners see what went missing
    (STOCK-56)."""
    asked = page_number(request.GET.get(PAGE))
    history = count_history_for(
        request.workshop, request.branch, asked, with_costs=_sees_cost(request)
    )
    context = {
        "history": history,
        "page_address": reverse("inventory:count_history"),
        "own_tab": STOCK_LIST,
    }
    return render(request, "inventory/count_history.html", context)
