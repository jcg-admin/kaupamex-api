"""Record rules de ``base`` — el rol de ``base_security.xml``.

En la referencia las record rules de un addon son DATO declarado en su
``security/`` (``odoo19c: odoo/addons/base/security/base_security.xml``;
en ``sale`` el archivo se llama ``security/ir_rules.xml``). Allá lo carga el
instalador del módulo; aquí lo siembra una **migración de datos**, que es el
camino que este árbol ya usa para lo que la referencia instala con el módulo
(``0017`` países, ``0026`` idiomas, ``0027`` grupos).

**Dos entradas, un solo cuerpo**, como ``res_groups_data``: :func:`seed` sobre
los modelos vivos —la que ``tests/conftest.py`` re-aplica tras un ``flush``
transaccional (:ref:`h-api-337`)— y :func:`seed_base_rules` sobre los
históricos, que es la de la migración. Ejecutar comportamiento de la app viva
desde una migración la ata a un estado del código que cambia bajo sus pies.

La regla multi-company canónica es GLOBAL (sin grupos) y su dominio es
verbatim el de la fuente: ``[('company_id', 'in', company_ids)]``
(``odoo19c: addons/account/security/account_security.xml:131``, y el mismo
en ``sale/security/ir_rules.xml``). ``company_ids`` en el contexto de
evaluación son las compañías ACTIVADAS (canal del dato, DEC-AISL-04): con
cero activadas la regla da ``IN []`` → cero filas (fail-closed como dato).
"""

from django.db import DEFAULT_DB_ALIAS

from addons.base.models.ir_rule import IrRule as _IrRule
from orm import commands, registry
from orm.environments import user_scope
from orm.utils import SUPERUSER_ID

#: El dominio multi-company de la fuente, verbatim.
DOMAIN_MULTICOMPANY = "[('company_id', 'in', company_ids)]"

#: (nombre de la regla, label Django del modelo). ``CompanySetting`` es el
#: único modelo de ``base`` con columna ``company_id`` scopeada por fila.
#: Las entradas ``dict`` son reglas de ``base_security.xml`` con su dominio:
#: ``ir_ui_view_custom_personal`` (``odoo19c: odoo/addons/base/security/
#: base_security.xml:50-54``) deja a cada usuario sólo sus personalizaciones.
_RULES = (
    ('Company Setting multi-company', 'base.CompanySetting'),
    # ``odoo19c: odoo/addons/base/security/base_security.xml:5-10``.
    {
        'name': 'res.users.log per user',
        'model': 'base.ResUsersLog',
        'domain_force': "[('create_uid','=', user.id)]",
        'perm_read': False,
    },
    # ``res.users.apikeys`` (``odoo19c: odoo/addons/base/security/
    # base_security.xml:185-205``).
    {
        'name': "Public users can't interact with keys at all",
        'model': 'base.ResUsersApikeys',
        'domain_force': "[(0, '=', 1)]",
        'groups': ['base.group_public'],
    },
    {
        'name': 'Users can read and delete their own keys',
        'model': 'base.ResUsersApikeys',
        'domain_force': "[('user_id', '=', user.id)]",
        'groups': ['base.group_portal', 'base.group_user'],
    },
    {
        'name': 'Administrators can view user keys to revoke them',
        'model': 'base.ResUsersApikeys',
        'domain_force': "[(1, '=', 1)]",
        'groups': ['base.group_system'],
    },
    {
        'name': 'ir.ui.view_custom rule',
        'model': 'base.IrUiViewCustom',
        'domain_force': "[('user_id','=',user.id)]",
    },
    # ``ir.filters`` (``odoo19c: odoo/addons/base/security/
    # base_security.xml:74-104``): todo para el administrador, propios o
    # compartidos para el empleado, sólo propios para portal y público.
    {
        'name': 'ir.filters.admin.all.rights',
        'model': 'base.IrFilters',
        'domain_force': "[(1, '=', 1)]",
        'groups': ['base.group_erp_manager'],
    },
    {
        'name': 'ir.filter: owner or global',
        'model': 'base.IrFilters',
        'domain_force': "[('user_ids','in',[False,user.id])]",
        'groups': ['base.group_user'],
    },
    {
        'name': 'ir.filter: portal/public',
        'model': 'base.IrFilters',
        'domain_force': "[('user_ids', 'in', user.ids)]",
        'groups': ['base.group_portal', 'base.group_public'],
    },
    # ``odoo19c: odoo/addons/base/security/base_security.xml:207-227``.
    {
        'name': 'Users can modify or delete embedded actions that they have '
                'created or that are shared',
        'model': 'base.IrEmbeddedActions',
        'domain_force': "[('user_id', 'in', [user.id, False])]",
        'groups': ['base.group_user'],
        'perm_read': False,
        'perm_create': False,
    },
    {
        'name': 'Admins have all the rights on embedded actions',
        'model': 'base.IrEmbeddedActions',
        'domain_force': "[(1, '=', 1)]",
        'groups': ['base.group_system'],
        'perm_read': False,
        'perm_create': False,
    },
    # ``odoo19c: odoo/addons/base/security/base_security.xml:256-261``.
    {
        'name': 'properties.base.definition: system all access',
        'model': 'base.PropertiesBaseDefinition',
        'domain_force': "[(1, '=', 1)]",
        'groups': ['base.group_system'],
    },
    # ``odoo19c: odoo/addons/base/security/base_security.xml:229-252``.
    {
        'name': 'Users can read only their own devices',
        'model': 'base.ResDevice',
        'domain_force': "[('user_id', '=', user.id)]",
        'groups': ['base.group_user'],
    },
    {
        'name': 'Administrators can read all devices',
        'model': 'base.ResDevice',
        'domain_force': "[(1, '=', 1)]",
        'groups': ['base.group_system'],
    },
    {
        'name': 'Users can read only their own device logs',
        'model': 'base.ResDeviceLog',
        'domain_force': "[('user_id', '=', user.id)]",
        'groups': ['base.group_user'],
    },
    {
        'name': 'Administrators can read all device logs',
        'model': 'base.ResDeviceLog',
        'domain_force': "[(1, '=', 1)]",
        'groups': ['base.group_system'],
    },
)


#: Los permisos de un ``ir.rule`` sin declarar, como el ``default=True`` de
#: sus cuatro campos.
_RULE_PERMS = ('perm_read', 'perm_write', 'perm_create', 'perm_unlink')


def _seed(IrRule, rules, using):
    """El cuerpo, sobre el modelo que le den — idempotente por nombre y modelo.

    Una entrada ``(nombre, modelo)`` es la regla multicompañía global. Una
    entrada ``dict`` es un ``<record model="ir.rule">`` de la fuente con sus
    claves: ``name``, ``model``, ``domain_force``, ``groups`` (identificadores
    externos) y ``perm_*`` (``odoo19c: odoo/addons/base/security/
    base_security.xml``). Los grupos se resuelven con el ``IrModelData`` del
    mismo registro de apps que ``IrRule``, así que vale igual sobre los
    modelos vivos y sobre los históricos de una migración.

    Corre como superusuario, como la carga de ``base_security.xml`` en la
    fuente: ``IrRule`` valida su dominio evaluándolo, y un dominio con
    ``user.id`` necesita un usuario.
    """
    with user_scope(SUPERUSER_ID):
        _seed_rules(IrRule, rules, using)


def _seed_rules(IrRule, rules, using):
    """El recorrido de :func:`_seed`, dentro del alcance del superusuario."""
    for rule in rules:
        if not isinstance(rule, dict):
            name, model_name = rule
            rule = {'name': name, 'model': model_name,
                    'domain_force': DOMAIN_MULTICOMPANY}
        defaults = {
            'domain_force': rule['domain_force'],
            **{perm: rule.get(perm, True) for perm in _RULE_PERMS},
        }
        # El nombre no basta como identidad: la fuente repite los tres de
        # ``res.users.apikeys`` en ``auth_totp.device``
        # (``odoo19c: addons/auth_totp/security/security.xml``), y allá los
        # separa el identificador externo de cada módulo. Aquí los separa el
        # modelo.
        record, _created = IrRule.objects.using(using).get_or_create(
            name=rule['name'],
            model_name=registry.identity_for_key(rule['model']),
            defaults=defaults)
        if rule.get('groups'):
            data = IrRule._meta.apps.get_model('base', 'IrModelData')
            group_ids = [
                data.objects.using(using).get(
                    module=xmlid.split('.', 1)[0],
                    name=xmlid.split('.', 1)[1]).res_id
                for xmlid in rule['groups']
            ]
            # ``groups`` lee un recordset: la siembra escribe la relación
            # con el gestor de Django de su base.
            commands.related_manager(record, 'groups').set(group_ids)


def seed(using=DEFAULT_DB_ALIAS):
    """Sobre los modelos vivos — entrada del catálogo de tests."""
    return _seed(_IrRule, _RULES, using)


def seed_base_rules(apps, alias):
    """Sobre los modelos históricos — entrada de la migración."""
    return _seed(apps.get_model('base', 'IrRule'), _RULES, alias)
