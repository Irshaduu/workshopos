"""Changes in suppliers: rules that change data (ADR-0005)."""

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404

from apps.suppliers.models import NAME_TAKEN, Shop
from apps.workshops.services import save_once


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


def turn_off(workshop, key):
    """A shop no longer used is turned off, never deleted (SHOP-9)."""
    return _set_turned_on(workshop, key, False)


def turn_on(workshop, key):
    """A shop used again is turned on, not added again (SHOP-5)."""
    return _set_turned_on(workshop, key, True)


def _set_turned_on(workshop, key, is_active):
    """Sets the state it is asked for, never a flip, so a repeat changes nothing and a double
    tap ends the way it was tapped (SHOP-11)."""
    with transaction.atomic():
        shop = _locked(workshop, key)
        if shop.is_active != is_active:
            shop.is_active = is_active
            shop.save(update_fields=["is_active"])
    return shop


def _locked(workshop, key):
    """The shop with this key, locked until the transaction ends."""
    return get_object_or_404(Shop.objects.for_workshop(workshop).select_for_update(), pk=key)
