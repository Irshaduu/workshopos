"""A payment to a shop and a shop's discount, and what PostgreSQL holds about them
(apps/suppliers/models.py, docs/rules/shops.md)."""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db.models import Value
from django.utils import timezone

from apps.audit.models import LABEL_MAX_LENGTH
from apps.core.tests.postgresql import refused_by_postgresql
from apps.suppliers.models import ShopDiscount, ShopPayment
from apps.suppliers.tests.factories import (
    ShopDiscountFactory,
    ShopFactory,
    ShopPaymentFactory,
)

pytestmark = pytest.mark.django_db

BOTH = pytest.mark.parametrize("factory", [ShopPaymentFactory, ShopDiscountFactory])


@BOTH
def test_shop_50_and_58_an_amount_is_above_zero(factory):
    for amount in ("0", "-5"):
        record = factory()
        record.amount = Decimal(amount)
        with pytest.raises(ValidationError) as refused:
            record.full_clean()
        assert "Type an amount above zero." in refused.value.message_dict["amount"]


@BOTH
def test_shop_50_and_58_postgresql_refuses_an_amount_of_zero_or_less(factory):
    record = factory()
    model = type(record)

    for amount in ("0", "-5"):
        refused_by_postgresql(
            # An expression goes straight to PostgreSQL, past the column's own rules.
            lambda amount=amount: model.objects.filter(pk=record.pk).update(
                amount=Value(Decimal(amount))
            ),
            f"suppliers_{model._meta.model_name}_amount_above_zero",
        )


def test_shop_50_postgresql_refuses_a_method_it_does_not_know():
    payment = ShopPaymentFactory()

    refused_by_postgresql(
        lambda: ShopPayment.objects.filter(pk=payment.pk).update(method="cheque"),
        "suppliers_shoppayment_method_known",
    )


@BOTH
def test_shop_3_postgresql_refuses_one_at_another_workshops_shop(factory):
    record = factory()
    model, theirs = type(record), ShopFactory()

    refused_by_postgresql(
        lambda: model.objects.filter(pk=record.pk).update(shop=theirs),
        f"suppliers_{model._meta.model_name}_shop_same_workshop",
    )


@BOTH
def test_shop_50_a_note_is_tidied_and_keeps_its_capitals(factory):
    record = factory()
    record.note = "  Weekly   collection, GPay "

    record.full_clean()

    assert record.note == "Weekly collection, GPay"


@BOTH
def test_shop_50_a_note_stops_at_255_characters(factory):
    record = factory()
    record.note = "n" * 256

    with pytest.raises(ValidationError) as refused:
        record.full_clean()
    assert list(refused.value.message_dict) == ["note"]


@BOTH
def test_shop_61_it_keeps_who_typed_it_and_when(factory):
    record = factory()

    assert record.typed_by is not None
    assert (timezone.now() - record.typed_at).total_seconds() < 60


def test_shop_54_a_payment_and_the_discount_typed_with_it_may_have_one_key():
    payment = ShopPaymentFactory()

    discount = ShopDiscountFactory(id=payment.pk, workshop=payment.workshop, shop=payment.shop)

    assert discount.pk == payment.pk
    assert (ShopPayment.objects.count(), ShopDiscount.objects.count()) == (1, 1)


def test_shop_47_each_says_what_it_is_its_day_and_its_amount():
    payment = ShopPaymentFactory(amount=Decimal("22000"), method="bank_transfer")
    discount = ShopDiscountFactory(amount=Decimal("150.50"))

    assert (str(payment), str(discount)) == ("Bank transfer 22,000", "Discount 150.50")
    assert (payment.day, discount.day) == (payment.paid_on, discount.given_on)


def test_change_2_the_change_history_names_it_by_its_shop_what_it_was_and_its_note():
    shop = ShopFactory(name="Kochi Spares")
    common = {"workshop": shop.workshop, "shop": shop}

    payment = ShopPaymentFactory(amount=Decimal("22000"), note="Weekly collection", **common)
    discount = ShopDiscountFactory(amount=Decimal("150"), **common)

    assert payment.change_label() == "Kochi Spares, Cash 22,000, Weekly collection"
    assert discount.change_label() == "Kochi Spares, Discount 150"


def test_change_2_a_long_name_and_a_long_note_are_cut_to_fit_the_change_history():
    shop = ShopFactory(name="S" * 150)
    payment = ShopPaymentFactory(workshop=shop.workshop, shop=shop, note="n" * 255)

    label = payment.change_label()

    assert len(label) == LABEL_MAX_LENGTH
    assert label.startswith("S" * 150 + ", Cash 1,000, nnn")
    assert label.endswith("n...")


@pytest.mark.parametrize("length", [200, 254])
def test_change_2_a_long_malayalam_note_is_cut_as_postgresql_counts_it(length):
    # Its signs, like the one that joins two letters, are characters of their own there.
    note = ("\u0d15\u0d4d" * 128)[:length]
    payment = ShopPaymentFactory(note=note)

    label = payment.change_label()

    assert len(label) <= LABEL_MAX_LENGTH
    assert label.startswith(f"{payment.shop.name}, Cash 1,000, \u0d15")
