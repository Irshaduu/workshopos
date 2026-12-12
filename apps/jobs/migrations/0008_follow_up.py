"""A visit keeps how its follow-up was closed, who closed it and when, and an inspection job keeps
the visit it came from (FOLLOW-3, FOLLOW-6). It adds columns, each empty or with a default in
the database, and changes no row."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

import apps.workshops.constraints


class Migration(migrations.Migration):
    dependencies = [
        ("jobs", "0007_no_charge"),
        ("staff", "0001_initial"),
        ("vehicles", "0002_a_car_can_be_left_with_no_plate"),
        ("workshops", "0003_letterhead"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="jobcard",
            name="follow_up_closed",
            field=models.CharField(
                blank=True,
                choices=[
                    ("closed", "Closed"),
                    ("inspection_added", "Inspection added"),
                    ("not_coming_back", "Not coming back"),
                ],
                db_default="",
                default="",
                editable=False,
                max_length=20,
                verbose_name="follow-up closed",
            ),
        ),
        migrations.AddField(
            model_name="jobcard",
            name="follow_up_closed_at",
            field=models.DateTimeField(
                blank=True, editable=False, null=True, verbose_name="follow-up closed at"
            ),
        ),
        migrations.AddField(
            model_name="jobcard",
            name="follow_up_closed_by",
            field=models.ForeignKey(
                blank=True,
                editable=False,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
                verbose_name="follow-up closed by",
            ),
        ),
        migrations.AddField(
            model_name="jobline",
            name="inspection_of",
            field=models.ForeignKey(
                blank=True,
                editable=False,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="inspections",
                to="jobs.jobcard",
                verbose_name="inspection of",
            ),
        ),
        migrations.AddConstraint(
            model_name="jobcard",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("follow_up_closed", ""),
                    ("follow_up_closed__in", ["closed", "inspection_added", "not_coming_back"]),
                    _connector="OR",
                ),
                name="jobs_jobcard_follow_up_closed_known",
            ),
        ),
        migrations.AddConstraint(
            model_name="jobcard",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(
                        ("follow_up_closed", ""),
                        ("follow_up_closed_at__isnull", True),
                        ("follow_up_closed_by__isnull", True),
                    ),
                    models.Q(
                        models.Q(("follow_up_closed", ""), _negated=True),
                        ("follow_up_closed_at__isnull", False),
                        ("follow_up_closed_by__isnull", False),
                    ),
                    _connector="OR",
                ),
                name="jobs_jobcard_follow_up_closed_whole",
            ),
        ),
        migrations.AddConstraint(
            model_name="jobline",
            constraint=apps.workshops.constraints.SameWorkshop(
                link="inspection_of", name="jobs_jobline_inspection_of_same_workshop"
            ),
        ),
    ]
