"""``res.currency`` en ``BaseModel``: ``decimal_places`` calculado almacenado.

≙ ``decimal_places = fields.Integer(compute='_compute_decimal_places',
store=True)`` (``odoo19c: odoo/addons/base/models/res_currency.py:39-40``).
La columna existía con ``default=2`` y la escribía ``save()``; ahora es el
calculado de la fuente, y las filas existentes se calculan como las de una
columna calculada nueva (``odoo19c: odoo/orm/models.py:3220-3238``).
"""

from django.db import migrations, models

from orm.migration_operations import ComputeStoredFields


class Migration(migrations.Migration):

    dependencies = [
        ('base', '0168_ir_cron_cron_name'),
    ]

    operations = [
        migrations.AlterField(
            model_name='rescurrency',
            name='decimal_places',
            field=models.IntegerField(
                editable=False,
                help_text='Decimales, computado de rounding (Odoo '
                          'decimal_places).'),
        ),
        ComputeStoredFields('base', 'rescurrency', ['decimal_places']),
    ]
