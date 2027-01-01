"""A settled bill keeps its own lines, its total and its mileage (SETTLE-74, ADR-0050), and each bill
saved before gets them here. Its total is what it was settled for: its payments with its discount,
never what its job card says now. Its lines are the done jobs of its card, with the whole total on
the first one, because a bill printed only their sum; with no job done it printed none, so its one
line has no words. A cancelled bill gets them the same way, from its card as it is today: until now
it kept none of its own, so a card that was changed after the cancel is all that is left to read.

It cannot be undone while a bill is cancelled: its lines and its mileage may say what its job card
says no longer, and an undo would lose them for good. All in one transaction."""

import uuid
from decimal import Decimal

import django.db.models.deletion
import django.db.models.functions.math
import django.db.models.functions.uuid
from django.db import migrations, models
from django.db.models import F, Q, Sum

import apps.core.money
import apps.workshops.constraints


def give_each_bill_its_lines(apps, schema_editor):
    """Each bill saved before gets its total, its mileage and its lines."""
    Bill = apps.get_model("billing", "Bill")
    BillLine = apps.get_model("billing", "BillLine")
    JobLine = apps.get_model("jobs", "JobLine")
    lines = []
    for bill in Bill.objects.select_related("job_card").annotate(paid=Sum("payments__amount")):
        bill.total = (bill.paid or 0) + bill.discount
        bill.mileage = bill.job_card.mileage
        bill.save(update_fields=["total", "mileage"])
        done = JobLine.objects.filter(job_card_id=bill.job_card_id, done=True).order_by("id")
        for number, words in enumerate(list(done.values_list("text", flat=True)) or [""]):
            lines.append(
                BillLine(
                    workshop_id=bill.workshop_id,
                    bill_id=bill.pk,
                    kind="job",
                    words=words,
                    amount=Decimal("0") if number else bill.total,
                )
            )
    BillLine.objects.bulk_create(lines)


def refuse_while_a_bill_is_cancelled(apps, schema_editor):
    """Undoing the migration is refused while any bill is cancelled, so what a cancelled bill said
    is never lost in silence (SETTLE-57, SETTLE-74)."""
    Bill = apps.get_model("billing", "Bill")
    if Bill.objects.filter(cancelled_at__isnull=False).exists():
        raise RuntimeError(
            "A bill is cancelled, so billing 0004 cannot be undone: its lines and its mileage "
            "would be lost, and its job card may say something else by now."
        )


class Migration(migrations.Migration):
    dependencies = [
        ("billing", "0003_cancel_bill"),
        ("jobs", "0009_bill_cancelled"),
        ("workshops", "0003_letterhead"),
    ]

    operations = [
        migrations.CreateModel(
            name="BillLine",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        db_default=django.db.models.functions.uuid.UUID7(),
                        default=uuid.uuid7,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                (
                    "workshop",
                    models.ForeignKey(
                        db_index=False,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="workshops.workshop",
                        verbose_name="workshop",
                    ),
                ),
                (
                    "bill",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="billing.bill",
                        verbose_name="bill",
                    ),
                ),
                (
                    "kind",
                    models.CharField(
                        choices=[("job", "Job"), ("part", "Part")],
                        max_length=10,
                        verbose_name="kind",
                    ),
                ),
                ("words", models.CharField(blank=True, max_length=150, verbose_name="words")),
                (
                    "quantity",
                    models.DecimalField(
                        blank=True,
                        decimal_places=2,
                        max_digits=8,
                        null=True,
                        verbose_name="quantity",
                    ),
                ),
                (
                    "customer_price",
                    apps.core.money.MoneyField(
                        allow_zero=True,
                        blank=True,
                        decimal_places=2,
                        max_digits=12,
                        null=True,
                        verbose_name="customer price per unit",
                    ),
                ),
                (
                    "amount",
                    apps.core.money.MoneyField(
                        allow_zero=True, decimal_places=2, max_digits=12, verbose_name="amount"
                    ),
                ),
            ],
            options={
                "verbose_name": "bill line",
                "verbose_name_plural": "bill lines",
                "ordering": ["id"],
                "abstract": False,
                "constraints": [
                    models.UniqueConstraint(
                        fields=("workshop", "id"), name="billing_billline_workshop_id"
                    ),
                    models.CheckConstraint(
                        condition=Q(kind__in=["job", "part"]), name="billing_billline_kind_known"
                    ),
                    models.CheckConstraint(
                        condition=Q(customer_price__gte=0),
                        name="billing_billline_customer_price_not_negative",
                        violation_error_message="An amount cannot be negative.",
                    ),
                    models.CheckConstraint(
                        condition=Q(amount__gte=0),
                        name="billing_billline_amount_not_negative",
                        violation_error_message="An amount cannot be negative.",
                    ),
                    models.CheckConstraint(
                        condition=(
                            Q(kind="job", quantity__isnull=True, customer_price__isnull=True)
                            | Q(
                                kind="part",
                                words__regex=r"\S",
                                quantity__isnull=False,
                                quantity__gt=0,
                                customer_price__isnull=False,
                                amount=django.db.models.functions.math.Round(
                                    F("quantity") * F("customer_price"), 2
                                ),
                            )
                        ),
                        name="billing_billline_a_job_or_a_whole_part",
                    ),
                ],
            },
        ),
        migrations.AddField(
            model_name="bill",
            name="mileage",
            field=models.PositiveIntegerField(blank=True, null=True, verbose_name="mileage"),
        ),
        # Empty for a moment, until each bill has its own.
        migrations.AddField(
            model_name="bill",
            name="total",
            field=apps.core.money.MoneyField(
                decimal_places=2, max_digits=12, null=True, verbose_name="total"
            ),
        ),
        migrations.RunPython(give_each_bill_its_lines, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="bill",
            name="total",
            field=apps.core.money.MoneyField(decimal_places=2, max_digits=12, verbose_name="total"),
        ),
        migrations.AddConstraint(
            model_name="bill",
            constraint=models.CheckConstraint(
                condition=Q(total__gt=0),
                name="billing_bill_total_above_zero",
                violation_error_message="Type an amount above zero.",
            ),
        ),
        migrations.AddConstraint(
            model_name="bill",
            constraint=models.CheckConstraint(
                condition=Q(discount__lt=F("total")), name="billing_bill_discount_below_total"
            ),
        ),
        # After the lines are in: PostgreSQL changes no table whose new rows wait for a link's check.
        migrations.AddConstraint(
            model_name="billline",
            constraint=apps.workshops.constraints.SameWorkshop(
                link="bill", name="billing_billline_bill_same_workshop"
            ),
        ),
        # Last, so an undo asks first.
        migrations.RunPython(migrations.RunPython.noop, refuse_while_a_bill_is_cancelled),
    ]
