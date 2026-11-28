"""``parent_id`` de ``ir.module.category`` con el nombre de la fuente.

≙ ``odoo19c: odoo/addons/base/models/ir_module.py:83-84``. El campo se
llamaba ``parent`` con columna ``parent_id``; el cambio es de estado: la
columna ya existe, y el reverso pasa a ``related_name='+'`` porque la
categoría declara su propio ``child_ids``. Diseño:
``designs/ir-module-category-parent-id.md``.
"""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('base', '0157_ir_module_country_ids'),
    ]

    operations = [migrations.SeparateDatabaseAndState(state_operations=[
        migrations.RenameField(
            model_name='irmodulecategory',
            old_name='parent',
            new_name='parent_id',
        ),
        migrations.AlterField(
            model_name='irmodulecategory',
            name='parent_id',
            field=models.ForeignKey(
                blank=True,
                db_column='parent_id',
                db_index=True,
                help_text='Odoo parent_id. Null = aplicación de nivel 0.',
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='+',
                to='base.irmodulecategory',
            ),
        ),
    ])]
