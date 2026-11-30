"""``res.currency.rate`` sobre ``BaseModel``.

≙ ``odoo19c: odoo/addons/base/models/res_currency.py:353-377``: ``name``
lleva el default ``context_today``, ``company`` el de la empresa raíz
activa. Diseño: ``designs/basemodel-adoption-res-currency-rate.md``.
"""


from addons.base.models.res_currency import _default_root_company_id
import django.db.models.deletion
import orm.fields_temporal
from decimal import Decimal
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("base", "0165_ir_default_field_id"),
    ]

    operations = [
        migrations.AlterField(
            model_name="rescurrencyrate",
            name="company",
            field=models.ForeignKey(
                blank=True,
                default=_default_root_company_id,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="currency_rates",
                to="base.rescompany",
            ),
        ),
        migrations.AlterField(
            model_name="rescurrencyrate",
            name="currency",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="rates",
                to="base.rescurrency",
            ),
        ),
        migrations.AlterField(
            model_name="rescurrencyrate",
            name="name",
            field=models.DateField(
                db_index=True, default=orm.fields_temporal._date_context_today
            ),
        ),
        migrations.AlterField(
            model_name="rescurrencyrate",
            name="rate",
            field=models.DecimalField(
                decimal_places=12,
                default=Decimal("1.0"),
                help_text="The rate of the currency to the currency of rate 1",
                max_digits=24,
            ),
        ),
    ]
