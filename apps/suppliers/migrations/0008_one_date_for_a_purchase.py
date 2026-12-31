from django.db import migrations, models


def give_each_its_date(apps, schema_editor):
    """A purchase saved with no date on its bill takes the day its goods came, so nothing of it moves:
    not its place on its shop's page, nor in what the payments cover."""
    Purchase = apps.get_model("suppliers", "Purchase")
    Purchase.objects.filter(bill_date__isnull=True).update(bill_date=models.F("came_on"))


def give_each_its_day_back(apps, schema_editor):
    """Undone, each purchase has its bill's date as the day its goods came: the day that it stands at,
    which is what the older code reads."""
    Purchase = apps.get_model("suppliers", "Purchase")
    Purchase.objects.update(came_on=models.F("bill_date"))


class Migration(migrations.Migration):
    """The bill's date is the one day of a purchase (ADR-0048). Its goods stay where they stand on the
    shelf, because their stock movements say that. It may be undone, also with purchases saved since."""

    dependencies = [
        ("suppliers", "0007_purchases_of_stock"),
    ]

    operations = [
        # Empty for a moment on the way back, until each has its day again.
        migrations.AlterField(
            model_name="purchase",
            name="came_on",
            field=models.DateField(null=True, verbose_name="came on"),
        ),
        migrations.RunPython(give_each_its_date, give_each_its_day_back),
        migrations.AlterField(
            model_name="purchase",
            name="bill_date",
            field=models.DateField(verbose_name="bill date"),
        ),
        migrations.RemoveField(
            model_name="purchase",
            name="came_on",
        ),
    ]
