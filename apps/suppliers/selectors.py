"""Reads for suppliers: rules that read data, never change it (ADR-0005)."""

from django.db.models.functions import Lower
from django.shortcuts import get_object_or_404

from apps.suppliers.models import Shop


def spare_shops_for(workshop):
    """The workshop's spare shops: those turned on, then those turned off, each by name,
    whatever the capitals (SHOP-13, SHOP-16)."""
    shops = list(Shop.objects.for_workshop(workshop).order_by(Lower("name")))
    return (
        [shop for shop in shops if shop.is_active],
        [shop for shop in shops if not shop.is_active],
    )


def shop_of(workshop, key):
    """The shop with this key, turned on or off. Any other record answers "not found"
    (SHOP-3, SHOP-12)."""
    return get_object_or_404(Shop.objects.for_workshop(workshop), pk=key)


def saved_shop(workshop, key):
    """The shop saved under this key; None when none is. A form that makes a new record asks
    this first (SHOP-6)."""
    return Shop.objects.for_workshop(workshop).filter(pk=key).first()
