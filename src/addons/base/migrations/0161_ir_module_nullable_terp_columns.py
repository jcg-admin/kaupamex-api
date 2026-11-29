"""``maintainer``, ``contributors`` e ``icon`` de ``ir.module.module``
admiten nulo, como en la fuente.

≙ ``odoo19c: odoo/addons/base/models/ir_module.py:752-768``:
``get_values_from_terp`` escribe ``False`` cuando el manifiesto no trae
esas claves, y la fuente guarda ``NULL``. Diseño:
``designs/ir-module-update-list.md``.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('base', '0160_address_fields_state_id_country_id'),
    ]

    operations = [
        migrations.AlterField(
            model_name='irmodule',
            name='contributors',
            field=models.TextField(
                blank=True, default='', null=True,
                help_text=('Odoo contributors. La fuente la declara Text '
                           'porque la lista se aplana a una cadena separada '
                           'por comas.'),
            ),
        ),
        migrations.AlterField(
            model_name='irmodule',
            name='icon',
            field=models.CharField(
                blank=True, default='', null=True,
                help_text=('Odoo icon: la RUTA del icono, no el binario. El '
                           'binario es icon_image, computado.'),
            ),
        ),
        migrations.AlterField(
            model_name='irmodule',
            name='maintainer',
            field=models.CharField(blank=True, default='', null=True),
        ),
    ]
