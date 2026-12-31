"""Changes in inventory: rules that change data (ADR-0005).

Stock changes only here, each change one stock movement (ADR-0046). Every change of a product, and
every count, runs in one transaction and locks the products' rows first, by their keys and with no
join, so two people at one product never both decide from one number.
"""

import datetime
import uuid
from dataclasses import dataclass
from decimal import Decimal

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
    cost_went_up_of,
    has_moved,
    named_alike,
    on_the_shelf,
    right_after,
    still_there,
)
from apps.workshops.services import KeyUsed, save_once

#: What a product's selling price is kept in: the price, who typed it last, and when (STOCK-50).
SELLING_PRICE = ("selling_price", "selling_price_typed_by", "selling_price_typed_at")
#: What a change of a product saves: the boxes of its card, in their order there.
PRODUCT_COLUMNS = ("category", "name", "unit", "usually_kept", *SELLING_PRICE)
UNIT_FIXED = _("Its unit is fixed now, because its stock has moved.")


class ProductTurnedOff(Exception):
    """A change to a product that is turned off: nothing of it changes until it is turned on
    (STOCK-5). It carries the product, so the page can name it."""

    def __init__(self, product):
        super().__init__(product.name)
        self.product = product


class SameName(Exception):
    """A product whose name looks like this one is there already, so it may be one product typed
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


class PriceMoved(Exception):
    """A product's mark Cost went up says something else by now than the page did, so a yes to keep
    its selling price is about figures that are gone: nothing is saved (STOCK-52)."""


class CategoryThere(Exception):
    """A category is given a name that another one has already: the page asks whether to move its
    products there (STOCK-2). It carries that category, and how many would move."""

    def __init__(self, category, products):
        super().__init__(category.name)
        self.category = category
        self.products = products


# ---------------------------------------------------------------------------------------
# Products, categories and selling prices (STOCK-1 to STOCK-6, STOCK-50, STOCK-52, STOCK-54)
# ---------------------------------------------------------------------------------------


def add_product(
    workshop, key, by, *, category, name, unit, usually_kept, selling_price=None, another=None
):
    """Adds a product, turned on, once, however many times its form is sent (STOCK-6). It answers
    with the product saved: a repeat gets the one saved first. Its selling price may stay empty
    (STOCK-50).

    `category` is the word typed: the one there is, whatever the capitals, or a new one (STOCK-2).
    A name its category has already raises ValidationError. One that looks like another product's
    raises SameName, unless the person said it is another product than `another`, the key of the one
    the page showed (STOCK-3).
    """
    with transaction.atomic():
        found = _may_be_there(workshop, key, name, category)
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
        _type_selling_price(product, selling_price, by)
        try:
            saved, _saved_now = save_once(product)
        except IntegrityError:
            # The name was free when it was checked, then another person took it.
            raise ValidationError({"name": [NAME_TAKEN]}) from None
    return saved


def change_product(workshop, key, by, *, changes, another=None):
    """Changes a product: only the boxes this person changed, so nobody undoes another person's save
    (STOCK-54, ADR-0030). Its unit changes only while nothing has moved it (STOCK-4), and a changed
    selling price keeps who typed it, and when (STOCK-50).

    The name asks as add_product() does. A turned-off product raises ProductTurnedOff (STOCK-5).
    """
    with transaction.atomic():
        product = _locked(workshop, key)
        if not product.is_active:
            raise ProductTurnedOff(product)
        name = changes.get("name", product.name)
        category = changes.get("category", product.category.name)
        found = _may_be_there(workshop, key, name, category)
        # A name that did not change was asked about when it was typed.
        if "name" in changes and found is not None and found.pk != another:
            raise SameName(found)
        if changes.get("unit", product.unit) != product.unit and has_moved(workshop, product):
            raise ValidationError({"unit": [UNIT_FIXED]})
        for box, value in changes.items():
            if box == "selling_price":
                _type_selling_price(product, value, by)
            else:
                setattr(product, box, _category(workshop, value) if box == "category" else value)
        product.full_clean()
        try:
            # Its own savepoint, so a refused save leaves this transaction working.
            with transaction.atomic():
                product.save(update_fields=list(PRODUCT_COLUMNS))
        except IntegrityError:
            raise ValidationError({"name": [NAME_TAKEN]}) from None
    return product


def keep_selling_price(workshop, branch, key, by, *, seen):
    """Types a product's selling price again as it is, because a person looked at its mark Cost
    went up and keeps the price, so the mark goes (STOCK-52). It answers with the product.

    `seen` is all that the mark said (CostWentUp.seen). When it says something else by now, as after
    one more purchase, nothing is saved and it raises PriceMoved. With no mark left, as on a double
    tap, there is nothing to do. A turned-off product raises ProductTurnedOff (STOCK-5).
    """
    with transaction.atomic():
        product = _locked(workshop, key)
        if not product.is_active:
            raise ProductTurnedOff(product)
        went_up = cost_went_up_of(workshop, branch, product)
        if went_up is not None:
            if went_up.seen != seen:
                raise PriceMoved
            _type_selling_price(product, product.selling_price, by)
            product.save(update_fields=list(SELLING_PRICE))
    return product


def _type_selling_price(product, price, by):
    """Gives a product its selling price, with who typed it and when, the moment Cost went up counts
    from (STOCK-50, STOCK-52). An empty one says neither."""
    typed = price is not None
    product.selling_price = price
    product.selling_price_typed_by = by if typed else None
    product.selling_price_typed_at = timezone.now() if typed else None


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
        # A new name is no change of a category's key, so a product that someone gives this category
        # to at this same moment never waits for these rows.
        categories = Category.objects.for_workshop(workshop).select_for_update(no_key=True)
        there = category_named(workshop, name)
        # Both rows at once, in the order of their keys, as every lock of several rows is taken.
        keys = {key} | ({there.pk} if there is not None else set())
        locked = {found.pk: found for found in categories.filter(pk__in=keys).order_by("pk")}
        category = locked.get(key)
        if category is None:
            raise Http404
        products = Product.objects.for_workshop(workshop)
        if there is None or there.pk == key:
            category.name = name
            category.full_clean()
            category.save(update_fields=["name"])
            return category, products.filter(category=category).count()
        target = locked[there.pk]
        # The products of both, locked before one moves and in the one order a purchase locks its
        # own in, so the two never wait for each other.
        inside = products.filter(category__in=[category.pk, target.pk]).order_by("pk")
        inside = list(inside.select_for_update())
        moving = [product for product in inside if product.category_id == category.pk]
        held_names = {one.name.lower() for one in inside if one.category_id == target.pk}
        if held_names and into != target.pk:
            raise CategoryThere(target, len(moving))
        both = sorted(product.name for product in moving if product.name.lower() in held_names)
        if both:
            raise ValidationError({"name": [_in_both(both)]})
        if not held_names:
            # Nothing is in it, so nobody sees it: it takes the spelling just typed.
            target.name = name
            target.save(update_fields=["name"])
        moved = products.filter(pk__in=[product.pk for product in moving])
        try:
            with transaction.atomic():
                moved.update(category=target)
        except IntegrityError:
            # Another person gave it a product of one of these names since its own were read.
            names = products.filter(category=target).values_list("name", flat=True)
            held_names = {held.lower() for held in names}
            both = sorted(one.name for one in moving if one.name.lower() in held_names)
            raise ValidationError({"name": [_in_both(both)]}) from None
    return target, len(moving)


def _in_both(names):
    """Why a move is refused: the two categories hold these names both (STOCK-3)."""
    return _("Both categories have %(names)s. Change one name first, then move them.") % {
        "names": ", ".join(names)
    }


def _may_be_there(workshop, key, name, category):
    """The product whose name looks like this one, in any category, so the page can ask whether it
    is the same one; None when there is none. The very name that its own category has already is
    refused (STOCK-3). `key` is the product's being saved: a double tap finds it saved already, and
    it is never its own other."""
    alike = named_alike(workshop, name, but=key)
    category = category_named(workshop, category)
    if category is not None and any(
        found.has_this_name and found.category_id == category.pk for found in alike
    ):
        raise ValidationError({"name": [NAME_TAKEN]})
    return alike[0] if alike else None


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


def lock_products(workshop, keys):
    """These products by their keys, all locked until the transaction ends, in one order, so two
    saves of the same products never wait for each other. One that is not this workshop's is not
    found. A purchase locks them after its shop's row (ADR-0046), before it reads a number or a
    count."""
    products = Product.objects.for_workshop(workshop).filter(pk__in=keys).order_by("pk")
    locked = {product.pk: product for product in products.select_for_update()}
    if len(locked) != len(set(keys)):
        raise Http404
    return locked


# ---------------------------------------------------------------------------------------
# Goods that come in (STOCK-20, STOCK-44, STOCK-46)
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class GoodsIn:
    """The goods of one line of a purchase, for the shelf: the key their stock movement has, how
    many of which product, from which moment, and what they cost, their share of what is owed for
    the bill (STOCK-44)."""

    key: uuid.UUID
    product: uuid.UUID
    quantity: Decimal
    happened_at: datetime.datetime
    cost: Decimal


def set_goods(workshop, branch, by, *, products, saved, goods):
    """Makes just these goods what came in with one purchase, each one stock movement (ADR-0046):
    new ones are added, those that changed are changed, and those no longer there are taken away.

    The caller runs the transaction, and locked the products first with lock_products(): `products`
    is its answer, and `saved` the purchase's movements, read after that lock, none for a new one.
    The shelf of a turned-off product never moves (check_goods_may_move()).
    """
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("Goods come in inside the transaction of their purchase (ADR-0046).")
    check_goods_may_move(products, saved, goods)
    kept = {movement.pk: movement for movement in saved}
    asked = {one.key: one for one in goods}
    new = []
    for one in goods:
        movement = kept.get(one.key)
        if movement is None:
            movement = StockMovement(
                id=one.key,
                workshop=workshop,
                branch=branch,
                product=products[one.product],
                kind=MovementKind.CAME_IN,
                typed_by=by,
            )
            new.append(movement)
        movement.product = products[one.product]
        movement.quantity, movement.happened_at = one.quantity, one.happened_at
        movement.cost = one.cost
        _check(movement)
        if one.key in kept:
            movement.save(update_fields=["quantity", "happened_at", "cost"])
    StockMovement.objects.for_workshop(workshop).for_branch(branch).bulk_create(new)
    gone = kept.keys() - asked.keys()
    StockMovement.objects.for_workshop(workshop).for_branch(branch).filter(pk__in=gone).delete()


def check_goods_may_move(products, saved, goods):
    """Refuses goods that would move the shelf of a turned-off product, with ProductTurnedOff
    (STOCK-5). Its arguments are set_goods()'s, which asks it too; a purchase asks it first, before
    any question of its own."""
    for product in goods_that_move(saved, goods):
        if not products[product].is_active:
            raise ProductTurnedOff(products[product])


def goods_that_move(saved, goods):
    """The products whose shelf these goods would move, by their keys: with new goods, another
    quantity or moment, or goods taken away. What they cost moves nothing."""
    asked = {one.key: one for one in goods}
    kept = {movement.pk for movement in saved}
    moved = [
        movement.product_id
        for movement in saved
        if not _is_the_same_place(movement, asked.get(movement.pk))
    ]
    return moved + [one.product for one in goods if one.key not in kept]


def _is_the_same_place(movement, one):
    """Whether these goods, None when they are taken away, leave the shelf's number as it is: the
    same quantity at the same moment."""
    return one is not None and (movement.quantity, movement.happened_at) == (
        one.quantity,
        one.happened_at,
    )


# ---------------------------------------------------------------------------------------
# Counting (STOCK-9 to STOCK-12)
# ---------------------------------------------------------------------------------------


def count_stock(workshop, branch, key, by, typed, *, reason=""):
    """Saves how many are really there, whole or not at all, once, however many times it is sent
    (STOCK-9, STOCK-12). `typed` holds a TypedCount for each product: one from a product's page, and
    every product at once for the opening stock, with the go-live tools. It answers with the stock
    movements saved, one for each, all under the send's one `key`.

    A count is of now: its moment comes after all that moved these products, so it holds it all
    (STOCK-10). When the number of one is no longer what the page said, it raises NumberMoved, and
    for a product turned off meanwhile ProductTurnedOff. A count that differs needs its reason, one
    for all of them, or ValidationError. A send under a used key that holds something else raises
    KeyUsed.
    """
    reason = kept_as_typed(reason)
    with transaction.atomic():
        products = lock_products(workshop, [count.product for count in typed])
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


def _after_all(workshop, branch, products):
    """The moment of a count or a use: now, and after all that moved any of these products on this
    shelf, so it never shares a moment with one of them, whatever the clock says (STOCK-46)."""
    moves = StockMovement.objects.for_workshop(workshop).for_branch(branch)
    last = moves.filter(product__in=products).aggregate(last=Max("happened_at"))["last"]
    now = timezone.now()
    return now if last is None else max(now, right_after(last))


def _check(movement):
    """Checks every rule of a movement that PostgreSQL would refuse in its own words, or round in
    silence, and the one it cannot see: a piece is a whole number (STOCK-4). Many are saved
    together, so it asks the database nothing."""
    if problem := unit_problem(movement.product.unit, movement.quantity):
        raise ValidationError({"quantity": [problem]})
    movement.clean_fields(exclude={"workshop", "branch", "product", "typed_by"})
    movement.clean()
