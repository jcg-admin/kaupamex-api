"""``date_range_ids`` de ``ir.sequence`` es un ``One2many`` del ``BaseModel``.

La clave ``sequence`` de ``ir.sequence.date_range`` deja de publicar el
acceso inverso de Django (``related_name='+'``): el lado ``One2many`` lo
declara ``IrSequence.date_range_ids``, como en la fuente
(``odoo19c: odoo/addons/base/models/ir_sequence.py:153``). Sólo cambia el
estado de migraciones; el esquema queda igual.
"""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("base", "0161_ir_module_nullable_terp_columns"),
    ]

    operations = [
        migrations.AlterField(
            model_name="irsequencedaterange",
            name="sequence",
            field=models.ForeignKey(
                help_text='Odoo sequence_id ("Main Sequence").',
                on_delete=django.db.models.deletion.CASCADE,
                related_name="+",
                to="base.irsequence",
            ),
        ),
    ]
