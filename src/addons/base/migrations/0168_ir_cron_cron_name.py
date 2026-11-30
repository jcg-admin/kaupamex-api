"""``cron_name`` de ``ir.cron`` como columna calculada almacenada.

≙ ``cron_name = fields.Char('Name', compute='_compute_cron_name',
store=True)`` (``odoo19c: odoo/addons/base/models/ir_cron.py:109``). Las
filas existentes se calculan como las de una columna calculada nueva
(``odoo19c: odoo/orm/models.py:3220-3238``); ``_order = 'cron_name, id'``
ordena por ella.
"""

from django.db import migrations, models

from orm.migration_operations import ComputeStoredFields


class Migration(migrations.Migration):

    dependencies = [
        ('base', '0167_res_lang_basemodel'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='ircron',
            options={
                'ordering': ['cron_name', 'id'],
                'verbose_name': 'Tarea programada',
                'verbose_name_plural': 'Tareas programadas',
            },
        ),
        migrations.AddField(
            model_name='ircron',
            name='cron_name',
            field=models.CharField(
                blank=True, default='', editable=False, max_length=255,
                verbose_name='Nombre'),
        ),
        ComputeStoredFields('base', 'ircron', ['cron_name']),
    ]
