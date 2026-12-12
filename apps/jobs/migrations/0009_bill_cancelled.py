"""A job card's step may be Bill cancelled, when its settled bill is cancelled and the card goes
back to the Completed list (SETTLE-59). It widens the step kind's check and changes no row."""

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("jobs", "0008_follow_up"),
        ("staff", "0001_initial"),
        ("workshops", "0003_letterhead"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="jobcardstep",
            name="jobs_jobcardstep_kind_known",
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
                    ("bill_cancelled", "Bill cancelled"),
                    ("no_charge", "No charge"),
                    ("no_charge_undone", "No charge undone"),
                ],
                max_length=30,
                verbose_name="kind",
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
                            "bill_cancelled",
                            "no_charge",
                            "no_charge_undone",
                        ],
                    )
                ),
                name="jobs_jobcardstep_kind_known",
            ),
        ),
    ]
