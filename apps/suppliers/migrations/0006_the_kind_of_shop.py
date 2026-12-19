from django.db import migrations, models
from django.db.models.functions import Lower


class Migration(migrations.Migration):
    """Every shop saved so far is on the Spare shops list, so each becomes a spare shop (SHOP-2)."""

    dependencies = [
        ("suppliers", "0005_shop_price_per_unit"),
    ]

    operations = [
        migrations.AddField(
            model_name="shop",
            name="kind",
            field=models.CharField(
                choices=[("spare", "Spare shop"), ("stock", "Stock shop")],
                default="spare",
                editable=False,
                max_length=10,
                verbose_name="kind",
            ),
            # Only for the shops there are: a new one always says its kind.
            preserve_default=False,
        ),
        migrations.AddConstraint(
            model_name="shop",
            constraint=models.CheckConstraint(
                condition=models.Q(("kind__in", ["spare", "stock"])),
                name="suppliers_shop_kind_known",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="shop",
            name="suppliers_shop_name_once",
        ),
        migrations.AddConstraint(
            model_name="shop",
            constraint=models.UniqueConstraint(
                Lower("name"),
                models.F("workshop"),
                models.F("kind"),
                name="suppliers_shop_name_once",
                violation_error_message="A shop with this name is already on the list. If it is turned off, turn it on again.",
            ),
        ),
        migrations.AlterConstraint(
            model_name="shop",
            name="suppliers_shop_cash_purchase_ready_made",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(
                        ("address", ""),
                        ("is_active", True),
                        ("is_cash_purchase", True),
                        ("name", "Cash purchase"),
                        ("phone", ""),
                    ),
                    models.Q(
                        ("is_cash_purchase", False),
                        models.Q(("name__iexact", "Cash purchase"), _negated=True),
                    ),
                    _connector="OR",
                ),
                name="suppliers_shop_cash_purchase_ready_made",
                violation_error_message="Cash purchase is the name of a ready-made shop, for what is paid on the spot. Give this shop another name.",
            ),
        ),
    ]
