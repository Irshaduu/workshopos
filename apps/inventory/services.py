"""Changes in inventory: rules that change data (ADR-0005).

Stock changes only here, each change one stock movement (ADR-0046). Every change of a product, and
every count, runs in one transaction and locks the products' rows first, by their keys and with no
join, so two people at one product never both decide from one number.
"""

import datetime

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.text import kept_as_typed
from apps.inventory.models import (
    NAME_TAKEN,
    TYPE_A_CATEGORY,
    WHY_DIFFERENT,
    Category,
    MovementKind,
    Product,
    StockMovement,
    unit_problem,
)
from apps.inventory.selectors import (
    category_named,
    has_moved,
    on_the_shelf,
    same_named,
    still_there,
)
from apps.workshops.services import KeyUsed, save_once

#: The boxes of a product, in their order on its card.
PRODUCT_BOXES = ("category", "name", "unit", "usually_kept")
UNIT_FIXED = _("Its unit is fixed now, because its stock has moved.")
#: The smallest step of a moment PostgreSQL keeps.
A_MOMENT = datetime.timedelta(microseconds=1)


class ProductTurnedOff(Exception):
    """A change to a product that is turned off: nothing of it changes until it is turned on
    (STOCK-5). It carries the product, so the page can name it."""

    def __init__(self, product):
        super().__init__(product.name)
        self.product = product


class SameName(Exception):
    """A product with this name is in another category already, so it may be one product typed
    twice: the page asks first (STOCK-3). It carries that product."""

    def __init__(self, product):
        super().__init__(product.name)
        self.product = product


class StillOnTheShelf(Exception):
    """A product is turned off only at 0 (STOCK-5). It carries the product, and every branch whose
    shelf is not at 0."""

    def __init__(self, product, branches):
        super().__init__(product.name)
        self.product = product
        self.branches = branches


class NumberMoved(Exception):
    """The number of these products is no longer what the count's page said, so what was counted is
    of a shelf that is gone: nothing is saved, and they are counted again (STOCK-12)."""

    def __init__(self, products):
        super().__init__(", ".join(product.name for product in products))
        self.products = products


class CategoryThere(Exception):
    """A category is given a name that another one has already: the page asks whether to move its
    products there (STOCK-2). It carries that category, and how many would move."""

    def __init__(self, category, products):
        super().__init__(category.name)
        self.category = category
        self.products = products


# ---------------------------------------------------------------------------------------
# Products and categories (STOCK-1 to STOCK-6, STOCK-54)
# ---------------------------------------------------------------------------------------


def add_product(workshop, key, *, category, name, unit, usually_kept, another=None):
    """Adds a product, turned on, once, however many times its form is sent (STOCK-6). It answers
    with the product saved: a repeat gets the one saved first.

    `category` is the word typed: the one there is, whatever the capitals, or a new one (STOCK-2).
    A name its category has already raises ValidationError. One that another category has raises
    SameName, unless the person said it is another product than `another`, the key of the one the
    page showed (STOCK-3).
    """
    with transaction.atomic():
        found = _same_name_elsewhere(workshop, key, name, category)
        if found is not None and found.pk != another:
            raise SameName(found)
        product = Product(
            id=key,
            workshop=workshop,
            category=_category(workshop, category),
            name=name,
            unit=unit,
            usually_kept=usually_kept,
        )
        try:
            saved, _saved_now = save_once(product)
        except IntegrityError:
            # The name was free when it was checked, then another person took it.
            raise ValidationError({"name": [NAME_TAKEN]}) from None
    return saved


def change_product(workshop, key, *, changes, another=None):
    """Changes a product: only the boxes this person changed, so nobody undoes another person's save
    (STOCK-54, ADR-0030). Its unit changes only while nothing has moved it (STOCK-4).

    The name asks as add_product() does. A turned-off product raises ProductTurnedOff (STOCK-5).
    """
    with transaction.atomic():
        product = _locked(workshop, key)
        if not product.is_active:
            raise ProductTurnedOff(product)
        name = changes.get("name", product.name)
        category = changes.get("category", product.category.name)
        found = _same_name_elsewhere(workshop, key, name, category)
        # A name that did not change was asked about when it was typed.
        if "name" in changes and found is not None and found.pk != another:
            raise SameName(found)
        if changes.get("unit", product.unit) != product.unit and has_moved(workshop, product):
            raise ValidationError({"unit": [UNIT_FIXED]})
        for box, value in changes.items():
            setattr(product, box, _category(workshop, value) if box == "category" else value)
        product.full_clean()
        try:
            # Its own savepoint, so a refused save leaves this transaction working.
            with transaction.atomic():
                product.save(update_fields=list(PRODUCT_BOXES))
        except IntegrityError:
            raise ValidationError({"name": [NAME_TAKEN]}) from None
    return product


def turn_off(workshop, key):
    """A product no longer kept is turned off, never deleted, and only when its number is 0 in every
    branch (STOCK-5). Its row is locked first, so a count at the same moment is seen or refused,
    never missed."""
    with transaction.atomic():
        product = _locked(workshop, key)
        if product.is_active and (branches := still_there(workshop, product)):
            raise StillOnTheShelf(product, branches)
        return _set_turned_on(product, False)


def turn_on(workshop, key):
    """A product kept again is turned on, not added again (STOCK-5)."""
    with transaction.atomic():
        return _set_turned_on(_locked(workshop, key), True)


def change_category(workshop, key, *, name, into=None):
    """Gives a category a new name, for every product in it (STOCK-2). It answers with the category
    its products are in now, and how many they are.

    A name that another category has raises CategoryThere, so the page asks. With `into`, that
    category's key, the person said yes: the products move there. Two products of one name cannot
    share a category, so a move that would make two is refused whole, naming them (STOCK-3).
    """
    name = kept_as_typed(name)
    if not name:
        raise ValidationError({"name": [TYPE_A_CATEGORY]})
    with transaction.atomic():
        categories = Category.objects.for_workshop(workshop).select_for_update()
        there = category_named(workshop, name)
        # Both rows at once, in the order of their keys, as every lock of several rows is taken.
        keys = {key} | ({there.pk} if there is not None else set())
        locked = {found.pk: found for found in categories.filter(pk__in=keys).order_by("pk")}
        category = locked.get(key)
        if category is None:
            raise Http404
        inside = Product.objects.for_workshop(workshop).filter(category=category)
        if there is None or there.pk == key:
            category.name = name
            category.full_clean()
            category.save(update_fields=["name"])
            return category, inside.count()
        moving = list(inside.values_list("name", flat=True))
        target = locked[there.pk]
        held = Product.objects.for_workshop(workshop).filter(category=target)
        held_names = set(held.values_list("name", flat=True))
        if held_names and into != target.pk:
            raise CategoryThere(target, len(moving))
        both = sorted(
            moved for moved in moving if moved.lower() in {name.lower() for name in held_names}
        )
        if both:
            raise ValidationError({"name": [_in_both(both)]})
        if not held_names:
            # Nothing is in it, so nobody sees it: it takes the spelling just typed.
            target.name = name
            target.save(update_fields=["name"])
        inside.update(category=target)
    return target, len(moving)


def _in_both(names):
    """Why a move is refused: the two categories hold these names both (STOCK-3)."""
    return _("Both categories have %(names)s. Change one name first, then move them.") % {
        "names": ", ".join(names)
    }


def _same_name_elsewhere(workshop, key, name, category):
    """The product of another category that has this name already, so the page can ask whether it is
    the same one; None when there is none. A name that its own category has already is refused
    (STOCK-3). `key` is the product's being saved: a double tap finds it saved already, and it is
    never its own other."""
    named = same_named(workshop, name, but=key)
    category = category_named(workshop, category)
    if category is not None and any(found.category_id == category.pk for found in named):
        raise ValidationError({"name": [NAME_TAKEN]})
    return named[0] if named else None


def _category(workshop, typed):
    """The category with this name, whatever the capitals, or a new one. One that no product holds
    any more is seen nowhere, so it takes the spelling just typed (STOCK-2)."""
    name = kept_as_typed(typed)
    if not name:
        raise ValidationError({"category": [TYPE_A_CATEGORY]})
    found = category_named(workshop, name)
    if found is None:
        found = Category(workshop=workshop, name=name)
        found.full_clean()
        try:
            with transaction.atomic():
                found.save()
        except IntegrityError:
            # Another person added it at this same moment.
            found = category_named(workshop, name)
    elif found.name != name and not _is_used(workshop, found):
        found.name = name
        found.save(update_fields=["name"])
    return found


def _is_used(workshop, category):
    return Product.objects.for_workshop(workshop).filter(category=category).exists()


def _set_turned_on(product, is_active):
    """Sets the state it is asked for, never a flip, so a repeat changes nothing."""
    if product.is_active != is_active:
        product.is_active = is_active
        product.save(update_fields=["is_active"])
    return product


def _locked(workshop, key):
    """The product with this key, locked until the transaction ends."""
    return get_object_or_404(Product.objects.for_workshop(workshop).select_for_update(), pk=key)


# ---------------------------------------------------------------------------------------
# Counting (STOCK-9 to STOCK-12)
# ---------------------------------------------------------------------------------------


def count_stock(workshop, branch, key, by, typed, *, reason=""):
    """Saves how many are really there, of one product or of many, whole or not at all, once,
    however many times it is sent (STOCK-9, STOCK-12). `typed` holds a TypedCount for each box that
    was filled. It answers with the stock movements saved, one for each, all under the send's one
    `key`.

    A count is of now: its moment comes after all that moved these products, so it holds it all
    (STOCK-10). When the number of one is no longer what the page said, it raises NumberMoved, and
    for a product turned off meanwhile ProductTurnedOff. A count that differs needs its reason, one
    for all of them, or ValidationError. A send under a used key that holds something else raises
    KeyUsed.
    """
    reason = kept_as_typed(reason)
    with transaction.atomic():
        products = _locked_together(workshop, [count.product for count in typed])
        saved = list(
            StockMovement.objects.for_workshop(workshop).for_branch(branch).filter(count_key=key)
        )
        if saved:
            if not _is_the_same_count(saved, typed, reason):
                raise KeyUsed
            return saved
        for product in products.values():
            if not product.is_active:
                raise ProductTurnedOff(product)
        shelves = on_the_shelf(workshop, branch).filter(pk__in=products)
        numbers = dict(shelves.values_list("pk", "on_the_shelf"))
        moved = [count for count in typed if count.said != numbers[count.product]]
        if moved:
            raise NumberMoved([products[count.product] for count in moved])
        if not reason and any(count.counted != count.said for count in typed):
            raise ValidationError({"reason": [WHY_DIFFERENT]})
        moment = _after_all(workshop, branch, products)
        movements = [
            StockMovement(
                workshop=workshop,
                branch=branch,
                product=products[count.product],
                kind=MovementKind.COUNTED,
                quantity=count.counted,
                said=count.said,
                # Kept only where it says something: a count that agrees needs no reason.
                reason=reason if count.counted != count.said else "",
                happened_at=moment,
                typed_by=by,
                count_key=key,
            )
            for count in typed
        ]
        for movement in movements:
            _check(movement)
        StockMovement.objects.for_workshop(workshop).for_branch(branch).bulk_create(movements)
    return movements


def _is_the_same_count(saved, typed, reason):
    """Whether what a used key saved is just what this send holds, so it is a double tap
    (STOCK-12)."""
    sent = {count.product: count.counted for count in typed}
    return sent == {movement.product_id: movement.quantity for movement in saved} and all(
        movement.reason in ("", reason) for movement in saved
    )


def _locked_together(workshop, keys):
    """These products by their keys, all locked until the transaction ends, in one order, so two
    saves of the same products never wait for each other. One that is not this workshop's is not
    found."""
    products = Product.objects.for_workshop(workshop).filter(pk__in=keys).order_by("pk")
    locked = {product.pk: product for product in products.select_for_update()}
    if len(locked) != len(set(keys)):
        raise Http404
    return locked


def _after_all(workshop, branch, products):
    """The moment of a count or a use: now, and after all that moved any of these products on this
    shelf, so it never shares a moment with one of them, whatever the clock says (STOCK-46)."""
    moves = StockMovement.objects.for_workshop(workshop).for_branch(branch)
    last = moves.filter(product__in=products).aggregate(last=Max("happened_at"))["last"]
    now = timezone.now()
    return now if last is None else max(now, last + A_MOMENT)


def _check(movement):
    """Checks every rule of a movement that PostgreSQL would refuse in its own words, or round in
    silence, and the one it cannot see: a piece is a whole number (STOCK-4). Many are saved
    together, so it asks the database nothing."""
    if problem := unit_problem(movement.product.unit, movement.quantity):
        raise ValidationError({"quantity": [problem]})
    movement.clean_fields(exclude={"workshop", "branch", "product", "typed_by"})
    movement.clean()
