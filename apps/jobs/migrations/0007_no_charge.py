"""A job card can end as No charge, with its steps No charge and No charge undone
(NOCHARGE-1, NOCHARGE-6, NOCHARGE-11). A No charge step keeps its reason, so an undo loses
nothing. It adds a column, with a default in the database, and changes no row."""

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("jobs", "0006_a_job_can_be_done"),
        ("staff", "0001_initial"),
        ("vehicles", "0002_a_car_can_be_left_with_no_plate"),
        ("workshops", "0003_letterhead"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="jobcard",
            name="jobs_jobcard_status_known",
        ),
        migrations.RemoveConstraint(
            model_name="jobcardstep",
            name="jobs_jobcardstep_kind_known",
        ),
        migrations.AddField(
            model_name="jobcardstep",
            name="reason",
            field=models.CharField(
                blank=True, db_default="", default="", max_length=255, verbose_name="reason"
            ),
        ),
        migrations.AlterField(
            model_name="jobcard",
            name="status",
            field=models.CharField(
                choices=[
                    ("open", "Open"),
                    ("completed", "Completed"),
                    ("cancelled", "Cancelled"),
                    ("settled", "Settled"),
                    ("no_charge", "No charge"),
                ],
                db_default="open",
                default="open",
                editable=False,
                max_length=20,
                verbose_name="status",
            ),
        ),
        migrations.AlterField(
            model_name="jobcardstep",
            name="kind",
            field=models.CharField(
                choices=[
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
                    ("no_charge", "No charge"),
                    ("no_charge_undone", "No charge undone"),
                ],
                max_length=30,
                verbose_name="kind",
            ),
        ),
        migrations.AddConstraint(
            model_name="jobcard",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("status__in", ["open", "completed", "cancelled", "settled", "no_charge"])
                ),
                name="jobs_jobcard_status_known",
            ),
        ),
        migrations.AddConstraint(
            model_name="jobcardstep",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    (
                        "kind__in",
                        [
                            "car_in",
                            "concern_pending",
                            "concern_working",
                            "concern_fixed",
                            "on_hold",
                            "off_hold",
                            "completed",
                            "completion_undone",
                            "cancelled",
                            "settled",
                            "no_charge",
                            "no_charge_undone",
                        ],
                    )
                ),
                name="jobs_jobcardstep_kind_known",
            ),
        ),
        migrations.AddConstraint(
            model_name="jobcardstep",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("kind", "no_charge"), ("reason__regex", "\\S")),
                    models.Q(models.Q(("kind", "no_charge"), _negated=True), ("reason", "")),
                    _connector="OR",
                ),
                name="jobs_jobcardstep_reason_only_on_no_charge",
            ),
        ),
    ]
