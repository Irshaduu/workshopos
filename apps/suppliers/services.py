"""Changes in suppliers: rules that change data (ADR-0005).

Every change that moves what is to pay to a shop runs in one transaction and locks the shop's row
first, with no join (SHOP-43). A shop turned off changes nothing (SHOP-12).
"""

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext_lazy as _

from apps.audit.models import ChangedRecord
from apps.audit.selectors import kept_change
from apps.audit.services import keep_change
from apps.core.text import tidy_spaces
from apps.suppliers.models import MONEY_BOXES, NAME_TAKEN, Shop, ShopPart, amount_of
from apps.suppliers.selectors import saved_part, to_pay_everywhere
from apps.workshops.services import save_once

WHY_CHANGED = _("Type why the amount changes.")
WHY_DELETED = _("Type why this part is deleted.")


class ShopTurnedOff(Exception):
    """A change to a shop that is turned off: nothing on it changes until it is turned on
    (SHOP-12). It carries the shop, so the page can name it."""

    def __init__(self, shop):
        super().__init__(shop.name)
        self.shop = shop


def add_shop(workshop, key, *, name, phone="", address=""):
    """Adds a shop, turned on, once, however many times its form is sent (SHOP-6).

    It answers with the shop saved: a repeat gets the one saved first. A taken name raises
    ValidationError (SHOP-5).
    """
    shop = Shop(id=key, workshop=workshop, name=name, phone=phone, address=address)
    try:
        saved, _saved_now = save_once(shop)
    except IntegrityError:
        # The name was free when it was checked, then another person took it.
        raise ValidationError(NAME_TAKEN) from None
    return saved


def change_shop(workshop, key, *, changes):
    """Changes the same record, so all that was bought from the shop and paid to it stays with
    it (SHOP-7). `changes` holds only the boxes this person changed, so nobody undoes another
    person's save (ADR-0030).

    A taken name raises ValidationError (SHOP-5), and a turned-off shop ShopTurnedOff (SHOP-12).
    """
    with transaction.atomic():
        shop = _locked(workshop, key)
        if not shop.is_active:
            raise ShopTurnedOff(shop)
        for box, value in changes.items():
            setattr(shop, box, value)
        shop.full_clean()
        try:
            # Its own savepoint, so a refused save leaves this transaction working.
            with transaction.atomic():
                shop.save(update_fields=["name", "phone", "address"])
        except IntegrityError:
            # The name was free when it was checked, then another person took it.
            raise ValidationError(NAME_TAKEN) from None
    return shop


class StillToPay(Exception):
    """A shop is not turned off while anything is to pay to it (SHOP-10). It carries the shop and
    how much, so the page can say both."""

    def __init__(self, shop, to_pay):
        super().__init__(shop.name)
        self.shop = shop
        self.to_pay = to_pay


def turn_off(workshop, key):
    """A shop no longer used is turned off, never deleted (SHOP-9), and only with nothing to pay
    to it in any branch (SHOP-10): its row is locked first, so a part added at the same moment is
    counted or refused, never missed."""
    with transaction.atomic():
        shop = _locked(workshop, key)
        if shop.is_active and (to_pay := to_pay_everywhere(workshop, shop)) > 0:
            raise StillToPay(shop, to_pay)
        return _set_turned_on(shop, False)


def turn_on(workshop, key):
    """A shop used again is turned on, not added again (SHOP-5)."""
    with transaction.atomic():
        return _set_turned_on(_locked(workshop, key), True)


def _set_turned_on(shop, is_active):
    """Sets the state it is asked for, never a flip, so a repeat changes nothing and a double
    tap ends the way it was tapped (SHOP-11)."""
    if shop.is_active != is_active:
        shop.is_active = is_active
        shop.save(update_fields=["is_active"])
    return shop


def _locked(workshop, key):
    """The shop with this key, locked until the transaction ends."""
    return get_object_or_404(Shop.objects.for_workshop(workshop).select_for_update(), pk=key)


# ---------------------------------------------------------------------------------------
# Shop parts (SHOP-18 to SHOP-33, SHOP-82)
# ---------------------------------------------------------------------------------------


class PartChanged(Exception):
    """This part's quantity or price changed after the card opened, or the card's key has kept a
    change already, or the send does not say what the card opened with, so the send is refused
    whole (SHOP-82). It carries the part as it is now."""

    def __init__(self, part):
        super().__init__(part.name)
        self.part = part


def add_part(
    workshop,
    branch,
    key,
    by,
    *,
    shop,
    name,
    quantity,
    ordered_on,
    received_on=None,
    ordered_for="",
    shop_price=None,
):
    """Adds a part bought from a shop, in hand, once, however many times its form is sent
    (SHOP-18, SHOP-33, SHOP-37). It answers with the part saved: a repeat gets the one saved
    first, and a key saved for a part of another shop is not found. A part with no price is Not
    priced, as every part Floor adds (SHOP-22, SHOP-32). A shop turned off since the form opened
    raises ShopTurnedOff (SHOP-14)."""
    with transaction.atomic():
        locked = _locked(workshop, shop.pk)
        if not locked.is_active and saved_part(workshop, branch, key) is None:
            raise ShopTurnedOff(locked)
        part, _saved_now = save_once(
            ShopPart(
                id=key,
                workshop=workshop,
                branch=branch,
                shop=locked,
                name=name,
                quantity=quantity,
                shop_price=shop_price,
                ordered_on=ordered_on,
                received_on=received_on,
                ordered_for=ordered_for,
                typed_by=by,
            ),
            parent="shop",
        )
    return part


def change_part(workshop, branch, key, change_key, by, *, changes, opened, reason=""):
    """Changes a part in hand, never its shop (SHOP-29): only the boxes this person changed, over
    the part as it is now (SHOP-82). It answers with the part.

    `opened` holds the quantity and the price its card opened with. A change to either is refused
    whole with PartChanged when someone else moved one of them meanwhile, unless the part already
    is as it was typed, which is a repeat. A send under a key kept already that types something
    else is no repeat: its card was opened again after its save, so it is refused the same way.

    A change that moves a priced part's amount needs its reason, and is kept in the change history
    under `change_key` (SHOP-30, CHANGE-19); typing a part's first price is none (CHANGE-7).
    """
    with transaction.atomic():
        part = _locked_part(workshop, branch, key)
        if part is None:
            raise Http404
        typed = {box: value for box, value in changes.items() if getattr(part, box) != value}
        if _is_kept(workshop, branch, change_key, part.pk):
            if typed:
                raise PartChanged(part)
            return part
        if not part.shop.is_active:
            raise ShopTurnedOff(part.shop)
        if typed.keys() & set(MONEY_BOXES) and any(
            opened.get(box) != getattr(part, box) for box in MONEY_BOXES
        ):
            raise PartChanged(part)
        before = {"shop_price": part.shop_price, "amount": part.amount}
        for box, value in typed.items():
            setattr(part, box, value)
        part.full_clean()
        after = {
            "shop_price": part.shop_price,
            "amount": amount_of(part.quantity, part.shop_price),
        }
        if before["amount"] is not None and after["amount"] != before["amount"]:
            if not tidy_spaces(reason):
                raise ValidationError({"reason": [WHY_CHANGED]})
            _keep(workshop, branch, part, change_key, by, before=before, after=after, reason=reason)
        if typed:
            part.save(update_fields=list(typed))
    return part


def delete_part(workshop, branch, key, change_key, by, *, reason):
    """Deletes a part in hand after its question, like one given back to the shop, and keeps its
    day and its amount in the change history, with the reason, in the same transaction (SHOP-31).
    It answers with the change that kept the delete. A repeat gets the one kept first; a part
    someone else deleted is not found, and the page asks kept_delete() who did (SHOP-82)."""
    with transaction.atomic():
        part = _locked_part(workshop, branch, key)
        if part is None:
            kept = kept_change(workshop, branch, change_key)
            if kept is None or kept.record_key != key or not kept.deleted:
                raise Http404
            return kept
        if not part.shop.is_active:
            raise ShopTurnedOff(part.shop)
        if not tidy_spaces(reason):
            raise ValidationError({"reason": [WHY_DELETED]})
        before = {"ordered_on": part.ordered_on, "amount": part.amount}
        kept = _keep(
            workshop, branch, part, change_key, by, before=before, after=None, reason=reason
        )
        part.delete()
    return kept


def _locked_part(workshop, branch, key):
    """The part with this key, with its shop, both locked until the transaction ends; None when
    there is none. The shop's row first (SHOP-43), then the part's, read again after both locks,
    so a save that waited sees the part as it is now. A part's shop never changes (SHOP-29), so
    the first read names the right shop."""
    part = saved_part(workshop, branch, key)
    if part is None:
        return None
    shop = _locked(workshop, part.shop_id)
    part = (
        ShopPart.objects.for_workshop(workshop)
        .for_branch(branch)
        .select_for_update()
        .filter(pk=key)
        .first()
    )
    if part is not None:
        part.shop = shop
    return part


def _is_kept(workshop, branch, change_key, part_key):
    """Whether this very change is kept already, so its send is a repeat (SHOP-33). A key is the
    change of one part only: any other part's send is not found."""
    kept = kept_change(workshop, branch, change_key)
    if kept is None:
        return False
    if kept.record_key != part_key:
        raise Http404
    return True


def _keep(workshop, branch, part, change_key, by, *, before, after, reason):
    """Keeps a part's change, or its delete, named by the part and its shop (CHANGE-2)."""
    return keep_change(
        workshop,
        branch,
        by,
        key=change_key,
        what=ChangedRecord.SHOP_PART,
        record_key=part.pk,
        label=f"{part.name}, {part.shop.name}",
        before=before,
        after=after,
        reason=reason,
    )
