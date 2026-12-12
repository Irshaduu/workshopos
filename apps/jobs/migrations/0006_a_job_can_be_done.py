"""A job has a Done tick (JOB-68, ADR-0042). Every job saved before it came counts as done, so
a bill settled before prints as it did (JOB-70)."""

from django.db import migrations, models


def mark_saved_jobs_done(apps, schema_editor):
    """Every job saved before the Done tick came counts as done (JOB-70): before it, a job was
    written after the work, so the bill listed every one."""
    JobLine = apps.get_model("jobs", "JobLine")
    JobLine.objects.update(done=True)


class Migration(migrations.Migration):
    dependencies = [
        ("jobs", "0005_a_job_card_can_be_completed"),
    ]

    operations = [
        migrations.AddField(
            model_name="jobline",
            name="done",
            field=models.BooleanField(db_default=False, default=False, verbose_name="done"),
        ),
        migrations.RunPython(mark_saved_jobs_done, migrations.RunPython.noop),
    ]
