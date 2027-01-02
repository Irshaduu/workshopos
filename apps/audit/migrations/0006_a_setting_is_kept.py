"""A change to a workshop's setting is kept in the change history too, with its number before and
after (CHANGE-18). An undo is refused by PostgreSQL once one is kept, because older code knows no such
change."""

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("audit", "0005_a_purchase_is_kept"),
        ("workshops", "0003_letterhead"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="change",
            name="audit_change_what_known",
        ),
        migrations.AlterField(
            model_name="change",
            name="what",
            field=models.CharField(
                choices=[
                    ("bill", "Bill"),
                    ("shop_part", "Shop part"),
                    ("shop_payment", "Shop payment"),
                    ("shop_discount", "Shop discount"),
                    ("purchase", "Purchase"),
                    ("setting", "Setting"),
                ],
                max_length=20,
                verbose_name="what",
            ),
        ),
        migrations.AddConstraint(
            model_name="change",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    (
                        "what__in",
                        [
                            "bill",
                            "shop_part",
                            "shop_payment",
                            "shop_discount",
                            "purchase",
                            "setting",
                        ],
                    )
                ),
                name="audit_change_what_known",
            ),
        ),
    ]
