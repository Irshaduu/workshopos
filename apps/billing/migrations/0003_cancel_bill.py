"""A bill settled by mistake can be cancelled (SETTLE-57, SETTLE-59, ADR-0043): it keeps who
cancelled it, when and why, in three columns that are empty, or have a default in the database,
so older code still saves a bill; a cancel comes after its settle. A job card may then have
several bills, at most one not cancelled, so the one-bill rule covers only those, and the job
card link gets its own index. A bill also keeps the plate it printed (SETTLE-34): each bill
saved before takes its job card's plate, which never changed while the card was settled.

It cannot be undone once a bill is cancelled: undoing it would drop who cancelled the bill, when
and why, and the cancelled bill would count again (SETTLE-58). All in one transaction."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import OuterRef, Subquery


def keep_each_bills_plate(apps, schema_editor):
    """Each bill saved before keeps its job card's plate: a settled card never changed, so it is
    the plate the bill printed (SETTLE-34)."""
    Bill = apps.get_model("billing", "Bill")
    JobCard = apps.get_model("jobs", "JobCard")
    plate = JobCard.objects.filter(pk=OuterRef("job_card_id")).values("plate")[:1]
    Bill.objects.update(plate=Subquery(plate))


def refuse_while_a_bill_is_cancelled(apps, schema_editor):
    """Undoing the migration is refused while any bill is cancelled, so no cancel is ever lost in
    silence (SETTLE-57, SETTLE-58)."""
    Bill = apps.get_model("billing", "Bill")
    if Bill.objects.filter(cancelled_at__isnull=False).exists():
        raise RuntimeError(
            "A bill is cancelled, so billing 0003 cannot be undone: it would drop who cancelled "
            "it, when and why, and the bill would count again."
        )


class Migration(migrations.Migration):
    dependencies = [
        ("billing", "0002_billing_settings"),
        ("jobs", "0009_bill_cancelled"),
        ("workshops", "0003_letterhead"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="bill",
            name="billing_bill_one_per_job_card",
        ),
        migrations.AddField(
            model_name="bill",
            name="cancel_reason",
            field=models.CharField(
                blank=True,
                db_default="",
                default="",
                editable=False,
                max_length=255,
                verbose_name="reason",
            ),
        ),
        migrations.AddField(
            model_name="bill",
            name="cancelled_at",
            field=models.DateTimeField(
                blank=True, editable=False, null=True, verbose_name="cancelled at"
            ),
        ),
        migrations.AddField(
            model_name="bill",
            name="cancelled_by",
            field=models.ForeignKey(
                blank=True,
                editable=False,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
                verbose_name="cancelled by",
            ),
        ),
        migrations.AddField(
            model_name="bill",
            name="plate",
            field=models.CharField(
                blank=True, db_default="", default="", max_length=20, verbose_name="plate number"
            ),
        ),
        migrations.RunPython(keep_each_bills_plate, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="bill",
            name="job_card",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="jobs.jobcard",
                verbose_name="job card",
            ),
        ),
        migrations.AddConstraint(
            model_name="bill",
            constraint=models.UniqueConstraint(
                condition=models.Q(("cancelled_at__isnull", True)),
                fields=("job_card",),
                name="billing_bill_one_not_cancelled_per_job_card",
                violation_error_message="This job card already has its bill.",
            ),
        ),
        migrations.AddConstraint(
            model_name="bill",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(
                        ("cancel_reason", ""),
                        ("cancelled_at__isnull", True),
                        ("cancelled_by__isnull", True),
                    ),
                    models.Q(
                        ("cancelled_at__isnull", False),
                        ("cancelled_by__isnull", False),
                        models.Q(("cancel_reason", ""), _negated=True),
                    ),
                    _connector="OR",
                ),
                name="billing_bill_cancelled_whole",
            ),
        ),
        migrations.AddConstraint(
            model_name="bill",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("cancelled_at__isnull", True),
                    ("cancelled_at__gte", models.F("settled_at")),
                    _connector="OR",
                ),
                name="billing_bill_cancelled_after_settled",
            ),
        ),
        # Last, so an undo asks first.
        migrations.RunPython(migrations.RunPython.noop, refuse_while_a_bill_is_cancelled),
    ]
