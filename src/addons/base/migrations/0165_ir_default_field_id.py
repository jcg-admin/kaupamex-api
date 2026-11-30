"""``ir.default`` toma la forma de la fuente: ``field_id`` y condición nula.

≙ ``odoo19c: odoo/addons/base/models/ir_default.py:20-28``. El campo
objetivo pasa de dos columnas de texto (``model``, ``field``) a la FK
``field_id`` sobre ``ir_model_fields``; ``user``/``company`` se renombran a
los nombres de la fuente sin tocar sus columnas; y la condición vacía, que el
puerto guardaba como ``''``, pasa a ``NULL``, que es lo que la fuente consulta
(``d.condition IS NULL``, ``:197``). Diseño:
``designs/basemodel-adoption-ir-default.md``.

Una fila cuyo ``(modelo, campo)`` no tiene fila en ``ir_model_fields`` no
tiene destino: la migración falla nombrándolas, en vez de borrarlas.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

from orm.registry import identity_for_key


def copy_field_id(apps, schema_editor):
    alias = schema_editor.connection.alias
    IrDefault = apps.get_model('base', 'IrDefault')
    IrModelFields = apps.get_model('base', 'IrModelFields')
    orphans = []
    for row in IrDefault.objects.using(alias).all():
        identity = identity_for_key(row.model) or row.model
        field_row = IrModelFields.objects.using(alias).filter(
            model=identity, name=row.field).first()
        if field_row is None:
            orphans.append(f'{row.pk}: {row.model}.{row.field}')
            continue
        IrDefault.objects.using(alias).filter(pk=row.pk).update(
            field_id=field_row.pk,
            condition=row.condition or None)
    if orphans:
        raise RuntimeError(
            'Filas de ir_default sin campo en ir_model_fields: '
            + ', '.join(orphans))


class Migration(migrations.Migration):

    dependencies = [
        ('base', '0164_seed_res_users_apikeys_security'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='irdefault',
            options={'ordering': ['id'], 'verbose_name': 'Valor por defecto',
                     'verbose_name_plural': 'Valores por defecto'},
        ),
        migrations.RemoveConstraint(
            model_name='irdefault',
            name='uq_ir_default_model_field_user_company_condition',
        ),
        migrations.RenameField(
            model_name='irdefault', old_name='user', new_name='user_id'),
        migrations.AlterField(
            model_name='irdefault',
            name='user_id',
            field=models.ForeignKey(
                blank=True, db_column='user_id', null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='ir_defaults', to=settings.AUTH_USER_MODEL),
        ),
        migrations.RenameField(
            model_name='irdefault', old_name='company',
            new_name='company_id'),
        migrations.AlterField(
            model_name='irdefault',
            name='company_id',
            field=models.ForeignKey(
                blank=True, db_column='company_id', null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='ir_defaults', to='base.rescompany'),
        ),
        migrations.AddField(
            model_name='irdefault',
            name='field_id',
            field=models.ForeignKey(
                db_column='field_id', null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='ir_defaults', to='base.irmodelfields'),
        ),
        migrations.AlterField(
            model_name='irdefault',
            name='condition',
            field=models.CharField(
                blank=True,
                help_text='If set, applies the default upon condition.',
                max_length=256, null=True),
        ),
        migrations.RunPython(copy_field_id, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='irdefault',
            name='field_id',
            field=models.ForeignKey(
                db_column='field_id',
                on_delete=django.db.models.deletion.CASCADE,
                related_name='ir_defaults', to='base.irmodelfields'),
        ),
        migrations.AlterField(
            model_name='irdefault',
            name='json_value',
            field=models.TextField(),
        ),
        migrations.RemoveField(model_name='irdefault', name='field'),
        migrations.RemoveField(model_name='irdefault', name='model'),
    ]
