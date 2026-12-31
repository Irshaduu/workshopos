from decimal import ROUND_HALF_UP, Decimal

from django.db import migrations, models


def shares(amounts, whole):
    """What each line's goods cost: its share of the whole, by its amount, to the paisa, with what is left
    over on the largest. A copy of the app's own rule of that day, because the app's goes on changing."""
    lines = sum(amounts)
    costs = [
        (whole * amount / lines).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        for amount in amounts
    ]
    left_over = sum(costs) - whole
    for index in sorted(range(len(costs)), key=lambda index: amounts[index], reverse=True):
        taken = min(left_over, costs[index])
        costs[index] -= taken
        left_over -= taken
    return costs


def work_costs_out_again(apps, purchase, whole):
    """Gives a purchase's goods on the shelf what they cost, when that is `whole` in all."""
    PurchaseLine = apps.get_model("suppliers", "PurchaseLine")
    StockMovement = apps.get_model("inventory", "StockMovement")
    lines = list(PurchaseLine.objects.filter(purchase=purchase).order_by("pk"))
    amounts = [line.amount for line in lines]
    if sum(amounts):
        for line, cost in zip(lines, shares(amounts, whole), strict=True):
            StockMovement.objects.filter(pk=line.movement_id).update(cost=cost)


def a_discount_makes_its_goods_cheaper(apps, schema_editor):
    """What a bill took off for goods given back becomes its discount, so its own total is owed. And the
    goods of each purchase with a discount cost what is owed for it, no more."""
    Purchase = apps.get_model("suppliers", "Purchase")
    for purchase in Purchase.objects.filter(total__gt=models.F("bill_total")):
        purchase.discount += purchase.total - purchase.bill_total
        purchase.total = purchase.bill_total
        purchase.save(update_fields=["discount", "total"])
    for purchase in Purchase.objects.filter(discount__gt=0):
        work_costs_out_again(apps, purchase, purchase.total)


def a_discount_changes_no_cost(apps, schema_editor):
    """Undone, the goods of a purchase with a discount cost what they did with it on top. What was taken
    off for goods given back stays a discount: nothing says any more which one it was."""
    Purchase = apps.get_model("suppliers", "Purchase")
    for purchase in Purchase.objects.filter(discount__gt=0):
        work_costs_out_again(apps, purchase, purchase.total + purchase.discount)


class Migration(migrations.Migration):
    """A bill may have a charge and a discount together, and either beside parts for a car, and what it
    takes off makes its goods cheaper (ADR-0049). It may be undone while no purchase has two of them:
    PostgreSQL then refuses the older rules, and nothing is changed."""

    dependencies = [
        ("inventory", "0004_the_unit_is_chosen"),
        ("suppliers", "0008_one_date_for_a_purchase"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="purchase",
            name="suppliers_purchase_more_or_less",
        ),
        migrations.RemoveConstraint(
            model_name="purchase",
            name="suppliers_purchase_one_reason",
        ),
        migrations.RunPython(a_discount_makes_its_goods_cheaper, a_discount_changes_no_cost),
        migrations.AddConstraint(
            model_name="purchase",
            constraint=models.CheckConstraint(
                condition=models.Q(("total__lte", models.F("bill_total"))),
                name="suppliers_purchase_total_within_its_bill",
            ),
        ),
    ]
