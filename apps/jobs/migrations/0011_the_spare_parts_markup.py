"""A workshop's own settings for its job cards: first its spare parts markup (PART-32, ADR-0052). Every
workshop starts with none, so nothing fills a price until its owner types one."""

import uuid

import django.core.validators
import django.db.models.deletion
import django.db.models.functions.uuid
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("jobs", "0010_an_amount_on_each_job"),
        ("workshops", "0003_letterhead"),
    ]

    operations = [
        migrations.CreateModel(
            name="JobsSettings",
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
                    "spare_markup",
                    models.PositiveSmallIntegerField(
                        blank=True,
                        help_text="The whole percent put on what a shop asks for a spare part.",
                        null=True,
                        validators=[django.core.validators.MaxValueValidator(999)],
                        verbose_name="spare parts markup",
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
            ],
            options={
                "verbose_name": "job card settings",
                "verbose_name_plural": "job card settings",
                "abstract": False,
                "constraints": [
                    models.UniqueConstraint(
                        fields=("workshop", "id"), name="jobs_jobssettings_workshop_id"
                    ),
                    models.UniqueConstraint(
                        fields=("workshop",), name="jobs_jobssettings_one_each"
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("spare_markup__lte", 999)),
                        name="jobs_jobssettings_markup_most",
                    ),
                ],
            },
        ),
    ]
