"""``state_id``/``country_id`` con los nombres de la fuente.

≙ ``odoo19c: odoo/addons/base/models/res_partner.py:267-268`` y
``res_country.py:204``. Los campos se llamaban ``state``/``country`` con
columnas ``state_id``/``country_id``; el cambio es de estado: las columnas
ya existen y no se tocan, y la restricción única del estado sigue sobre la
misma columna. Los de ``res.company`` son calculados, sin
columna, y no necesitan operación. Diseño:
``designs/address-fields-state-id-country-id.md``.
"""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('base', '0159_ir_module_icon_image'),
    ]

    operations = [migrations.SeparateDatabaseAndState(state_operations=[
        migrations.RenameField(
            model_name='rescountrystate',
            old_name='country',
            new_name='country_id',
        ),
        migrations.AlterField(
            model_name='rescountrystate',
            name='country_id',
            field=models.ForeignKey(
                db_column='country_id',
                help_text='País (Odoo country_id).',
                on_delete=django.db.models.deletion.PROTECT,
                related_name='state_ids',
                to='base.rescountry',
            ),
        ),
        migrations.AlterModelOptions(
            name='rescountrystate',
            options={
                'ordering': ['country_id', 'code'],
                'verbose_name': 'Estado / provincia',
                'verbose_name_plural': 'Estados / provincias',
            },
        ),
        migrations.RemoveConstraint(
            model_name='rescountrystate',
            name='unique_state_country_code',
        ),
        migrations.AddConstraint(
            model_name='rescountrystate',
            constraint=models.UniqueConstraint(
                fields=('country_id', 'code'),
                name='unique_state_country_code',
            ),
        ),
        migrations.RenameField(
            model_name='respartner',
            old_name='state',
            new_name='state_id',
        ),
        migrations.AlterField(
            model_name='respartner',
            name='state_id',
            field=models.ForeignKey(
                blank=True,
                db_column='state_id',
                help_text='Estado/provincia (Odoo state_id).',
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='partners',
                to='base.rescountrystate',
            ),
        ),
        migrations.RenameField(
            model_name='respartner',
            old_name='country',
            new_name='country_id',
        ),
        migrations.AlterField(
            model_name='respartner',
            name='country_id',
            field=models.ForeignKey(
                blank=True,
                db_column='country_id',
                help_text='País (Odoo country_id).',
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='partners',
                to='base.rescountry',
            ),
        ),
    ])]
