"""Las reglas de ``res.users.apikeys``.

≙ ``odoo19c: odoo/addons/base/security/base_security.xml:185-205``. Las
dos filas de ACL (``ir.model.access.csv:92-93``) ya venían derivadas del
CSV; ``seed_base_acl`` es idempotente y sólo confirma que están. Diseño:
``designs/basemodel-adoption-res-users-apikeys.md``.
"""

from django.db import migrations

from addons.base.security.base_security import seed_base_rules
from addons.base.security.ir_model_access import seed_base_acl


def seed(apps, schema_editor):
    alias = schema_editor.connection.alias
    seed_base_acl(apps, alias)
    seed_base_rules(apps, alias)


class Migration(migrations.Migration):

    dependencies = [
        ('base', '0163_respartnerbank_basemodel'),
    ]

    operations = [
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
