"""Each job has an amount of its own, in place of the one labour charge of its card, and may be put
off for later (JOB-73 to JOB-75, ADR-0051). A step says what a saved price was and what it became
(JOB-78).

The cards saved before keep their sum: a card's labour charge goes on its first done job, else on its
first job, else on a new done job called Labour. Its other done jobs get 0, because their labour sits
on that one (JOB-73), so its bill can be settled as it is. A job not done stays empty, which is not
priced yet.

An undo gives each card the labour charge that its done jobs add up to, or with none done what its jobs
were quoted at, and loses each job's own amount and what was put off. PostgreSQL refuses it once a price has changed, because older code knows
no such step."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import Count, F, Q, Sum

import apps.core.money

KINDS = [
    ("car_in", "Car in"),
    ("concern_pending", "Concern pending"),
    ("concern_working", "Concern working"),
    ("concern_fixed", "Concern fixed"),
    ("on_hold", "On hold"),
    ("off_hold", "Off hold"),
    ("completed", "Completed"),
    ("completion_undone", "Completion undone"),
    ("cancelled", "Cancelled"),
    ("settled", "Settled"),
    ("bill_cancelled", "Bill cancelled"),
    ("no_charge", "No charge"),
    ("no_charge_undone", "No charge undone"),
    ("price_changed", "Price changed"),
]


def give_each_labour_charge_to_a_job(apps, schema_editor):
    """A card's labour charge on one of its jobs, and 0 on its other done ones, so the card comes to
    the same as before."""
    JobCard = apps.get_model("jobs", "JobCard")
    JobLine = apps.get_model("jobs", "JobLine")
    for card in JobCard.objects.filter(labour__gt=0).order_by("id"):
        jobs = JobLine.objects.filter(job_card=card)
        job = jobs.order_by("-done", "id").first()
        if job is None:
            job = JobLine(workshop_id=card.workshop_id, job_card=card, text="Labour", done=True)
        job.amount = card.labour
        job.save()
        jobs.filter(done=True).exclude(pk=job.pk).update(amount=0)
    # The links of the new jobs are checked now. Left to the end, as they are by themselves, they stop
    # the index of `later_by`, which Django also makes at the end.
    schema_editor.connection.check_constraints()


def give_each_card_its_labour_charge_back(apps, schema_editor):
    """The undo: what a card's done jobs add up to, which is what its bill charged for them. With no
    job done, what its jobs were quoted at, because that is where its one labour charge went."""
    JobCard = apps.get_model("jobs", "JobCard")
    JobLine = apps.get_model("jobs", "JobLine")
    sums = JobLine.objects.values("job_card").annotate(
        done_jobs=Count("pk", filter=Q(done=True)),
        charged=Sum("amount", filter=Q(done=True)),
        quoted=Sum("amount", filter=Q(later_at__isnull=True)),
    )
    for card in sums:
        labour = card["charged"] if card["done_jobs"] else card["quoted"]
        if labour:
            JobCard.objects.filter(pk=card["job_card"]).update(labour=labour)


class Migration(migrations.Migration):
    dependencies = [
        ("jobs", "0009_bill_cancelled"),
        ("staff", "0001_initial"),
        ("workshops", "0003_letterhead"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="jobline",
            name="amount",
            field=apps.core.money.MoneyField(
                allow_zero=True,
                blank=True,
                decimal_places=2,
                max_digits=12,
                null=True,
                verbose_name="amount",
            ),
        ),
        migrations.AddField(
            model_name="jobline",
            name="later_at",
            field=models.DateTimeField(
                blank=True, editable=False, null=True, verbose_name="put off at"
            ),
        ),
        migrations.AddField(
            model_name="jobline",
            name="later_by",
            field=models.ForeignKey(
                blank=True,
                editable=False,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
                verbose_name="put off by",
            ),
        ),
        migrations.AddConstraint(
            model_name="jobline",
            constraint=models.CheckConstraint(
                condition=Q(amount__gte=0),
                name="jobs_jobline_amount_not_negative",
                violation_error_message="An amount cannot be negative.",
            ),
        ),
        migrations.AddConstraint(
            model_name="jobline",
            constraint=models.CheckConstraint(
                condition=(
                    Q(later_at__isnull=True, later_by__isnull=True)
                    | Q(later_at__isnull=False, later_by__isnull=False)
                ),
                name="jobs_jobline_later_whole",
            ),
        ),
        migrations.AddConstraint(
            model_name="jobline",
            constraint=models.CheckConstraint(
                condition=Q(later_at__isnull=True) | Q(done=False),
                name="jobs_jobline_done_or_later",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="jobcardstep",
            name="jobs_jobcardstep_kind_known",
        ),
        migrations.AlterField(
            model_name="jobcardstep",
            name="kind",
            field=models.CharField(choices=KINDS, max_length=30, verbose_name="kind"),
        ),
        migrations.AddConstraint(
            model_name="jobcardstep",
            constraint=models.CheckConstraint(
                condition=Q(kind__in=[kind for kind, _word in KINDS]),
                name="jobs_jobcardstep_kind_known",
            ),
        ),
        migrations.AddField(
            model_name="jobcardstep",
            name="about",
            field=models.CharField(
                blank=True,
                db_default="",
                default="",
                max_length=255,
                verbose_name="what it is about",
            ),
        ),
        migrations.AddField(
            model_name="jobcardstep",
            name="was",
            field=models.CharField(
                blank=True, db_default="", default="", max_length=255, verbose_name="before"
            ),
        ),
        migrations.AddField(
            model_name="jobcardstep",
            name="now",
            field=models.CharField(
                blank=True, db_default="", default="", max_length=255, verbose_name="after"
            ),
        ),
        migrations.AddConstraint(
            model_name="jobcardstep",
            constraint=models.CheckConstraint(
                condition=(
                    (
                        Q(
                            kind="price_changed",
                            about__regex=r"\S",
                            was__regex=r"^[0-9]+\.[0-9]{2}$",
                            now__regex=r"^([0-9]+\.[0-9]{2})?$",
                        )
                        & ~Q(was=F("now"))
                    )
                    | (~Q(kind="price_changed") & Q(about="", was="", now=""))
                ),
                name="jobs_jobcardstep_a_price_says_what_changed",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="jobcard",
            name="jobs_jobcard_labour_not_negative",
        ),
        migrations.RunPython(
            give_each_labour_charge_to_a_job, give_each_card_its_labour_charge_back
        ),
        migrations.RemoveField(
            model_name="jobcard",
            name="labour",
        ),
    ]
