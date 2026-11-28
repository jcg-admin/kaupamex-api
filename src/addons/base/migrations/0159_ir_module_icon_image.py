"""El ``help_text`` de ``icon`` deja de declarar ``icon_image`` sin portar.

≙ ``odoo19c: odoo/addons/base/models/ir_module.py:322-324``. El binario
``icon_image`` y ``icon_flag`` son ahora calculados no almacenados
(``_get_icon_image``), sin columna; el cambio es sólo el texto de ayuda de
``icon``. Diseño: ``designs/ir-module-icon-image.md``.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("base", "0158_ir_module_category_parent_id"),
    ]

    operations = [
        migrations.AlterField(
            model_name="irmodule",
            name="icon",
            field=models.CharField(
                blank=True,
                default="",
                help_text=(
                    "Odoo icon: la RUTA del icono, no el binario. El binario "
                    "es icon_image, computado."
                ),
            ),
        ),
    ]
