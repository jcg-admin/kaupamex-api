"""
SystemParameter (L2) — config runtime global key/value (app ``addons.base``).

Portación de ``ir.config_parameter``
(``odoo19c: odoo/addons/base/models/ir_config_parameter.py``, 125 líneas).
Diseño: capa L2 de ``analisis-estrategia-configuracion-capas``; la adopción
de ``BaseModel`` está en
``scripts/workbench/orm-continuation-plan-20261103T095630/designs/
basemodel-adoption-ir-config-parameter.md``.

Correspondencia con la fuente:

- ``key = Char(required=True)`` + ``_key_uniq`` -> ``CharField(unique=True)``
  con ``max_length=255``. El objeto de tabla ``_key_uniq`` con su nombre va
  con la tarea de objetos de tabla (sucesor registrado en el diseño).
- ``value = Text(required=True)`` -> ``TextField``.
- ``_default_parameters`` (``:18-25``) con su nombre; pertenecer al dict
  protege la clave contra borrado y renombrado. No existe una columna
  ``is_system`` en la fuente (H-CFG-IMPL-01).
- ``init``, ``get_param``, ``_get_param`` y ``set_param`` son métodos de
  instancia (``@api.model``) como en la fuente; la base es la de
  ``self.env``. Los consumidores leen con
  ``env()['ir.config_parameter'].sudo().get_param(...)`` porque la ACL sólo
  admite ``group_system`` (``ir.model.access.csv:118``).
- ``@ormcache('key', cache='stable')`` + ``clear_cache('stable')`` -> los
  mismos (H-API-864); el contenedor es el ``Registry`` de la base de
  ``self.env``.
- Clase ``SystemParameter`` y tabla ``system_parameter`` frente a
  ``IrConfig_Parameter`` / ``ir_config_parameter`` de la fuente: sucesor
  ``ir-config-parameter-class-and-table-0397`` registrado en el diseño.
"""

import datetime
import uuid

from django.db import models as django_models

import api
import models
from exceptions import ValidationError
from orm import registry
from orm.environments import Environment, env
from orm.models import RecordLoaderMixin
from orm.utils import SUPERUSER_ID
from tools import config
from tools.cache import ormcache
from tools.sql import SQL

# Parámetros sembrados al inicializar la instancia (Odoo
# ``_default_parameters``,
# líneas 18-25 de ir_config_parameter.py, v19/v18 idénticas). Pertenecer a este
# dict == estar protegido contra borrado y renombrado. El valor es un callable
# perezoso (se evalúa al sembrar), fiel a Odoo.
#
# ``authz.reauth_ttl`` y ``backup.alert_email`` migran aquí desde
# ``config.settings.base`` (slice 2 de ``implementar-systemparameter-l2`,
# cierra el drift H-API-CFG-01/02 de
# :ref:`hallazgos-estrategia-configuracion-kaupamex`): eran tunables globales
# con ``default=`` cableado en código (el de ``backup.alert_email`` además
# stale — ``kaupamex.com`` tras el rename L0 a Kaupamex, SOL-087). Se
# preserva el valor operativo previo (900 s) y se corrige el dominio del
# email a ``kaupamex.com``.
_default_parameters = {
    'database.secret': lambda: str(uuid.uuid4()),
    'database.uuid': lambda: str(uuid.uuid1()),
    # ≙ ``fields.Datetime.now``: la hora local sin microsegundos.
    'database.create_date': (
        lambda: datetime.datetime.now().replace(microsecond=0)),
    'web.base.url': lambda: 'http://localhost:%s' % config.http_port(),
    'base.login_cooldown_after': lambda: 10,
    'base.login_cooldown_duration': lambda: 60,
    'authz.reauth_ttl': lambda: '900',
    'backup.alert_email': lambda: 'admin@kaupamex.com',
}


class SystemParameter(models.BaseModel, RecordLoaderMixin):
    """Per-database storage of configuration key-value pairs.

    Docstring de la fuente, verbatim (``:29``). Vive en el plano de control
    (``default``); no es per-empresa (eso es L3).

    Cabecera — los 5 atributos de clase que la referencia declara
    (``:30-34``), portados verbatim junto a su forma Django derivada
    (``atributos-de-clase-de-modelo.md``). ``_allow_sudo_commands = False``
    lo consume ``_check_sudo_commands`` de los comandos x2many.
    """

    _name = 'ir.config_parameter'
    _description = 'System Parameter'
    _rec_name = 'key'
    _order = 'key'
    _allow_sudo_commands = False
    #: La tabla sigue siendo la del puerto mientras el sucesor
    #: ``ir-config-parameter-class-and-table-0397`` no la renombre; el SQL de
    #: :meth:`_get_param` la lee de aquí, como allá de ``self._table``.
    _table = 'system_parameter'

    key = django_models.CharField(max_length=255, unique=True)
    value = django_models.TextField()

    class Meta:
        db_table = 'system_parameter'
        ordering = ['key']
        verbose_name = 'System Parameter'
        verbose_name_plural = 'System Parameters'

    @classmethod
    def init(cls, force=False, using=None):
        """≙ ``init`` (``:45-56``). Docstring de la fuente, verbatim:
        *"Initializes the parameters listed in _default_parameters. It
        overrides existing parameters if force is True."*

        Lleva la forma de :meth:`orm.models.BaseModel.init` de este árbol:
        ``classmethod`` con ``using``, porque ``Registry.init_models`` lo
        llama así sobre cada modelo dentro de su entorno de superusuario. El
        cuerpo es el de la fuente sobre el recordset de ese entorno (o de la
        base ``using`` si se pide otra).

        La fuente lo decora con ``@mute_logger`` sobre su propio logger; este
        módulo no registra nada, así que no hay salida que silenciar.
        """
        current = env()
        if using and current.db_alias != using:
            current = Environment(using, SUPERUSER_ID, {})
        # avoid prefetching during module installation, as the res_users
        # table may not have all prescribed columns
        self = current[cls._name].with_context(prefetch_fields=False)
        # ``search`` es de clase y lee los canales: el ``sudo()`` de la fuente
        # se aplica entrando en su entorno (sucesor
        # ``create-returns-caller-env-0397``).
        with self.sudo().env:
            for key, func in _default_parameters.items():
                # force=True skips search and always performs the 'if' body
                # (because ids=False)
                params = self.sudo().search([('key', '=', key)])
                if force or not params:
                    params.set_param(key, func())

    #: Alias de :meth:`init` que conservan sus llamadores de test; ``init``
    #: existe con el nombre de la fuente y lleva el cuerpo.
    seed = init

    @api.model
    def get_param(self, key, default=False):
        """≙ ``get_param`` (``:59-71``). Docstring de la fuente, verbatim:
        *"Retrieve the value for a given key."*

        El ``or default`` implica que un valor almacenado vacío también
        devuelve ``default`` (H-CFG-IMPL-03), como en la fuente.
        """
        self.browse().check_access('read')
        return self._get_param(key) or default

    @api.model
    @ormcache('key', cache='stable')
    def _get_param(self, key):
        """≙ ``_get_param`` (``:73-80``)."""
        # we bypass the ORM because get_param() is used in some field's
        # depends, and must therefore work even when the ORM is not ready to
        # work
        self.flush_model(['key', 'value'])
        rows = self.env.execute_query(SQL(
            'SELECT value FROM %s WHERE key = %s',
            SQL.identifier(self._table), key))
        return rows[0][0] if rows else None

    @api.model
    def set_param(self, key, value):
        """≙ ``set_param`` (``:82-104``). Docstring de la fuente, verbatim:
        *"Sets the value of a parameter. Returns the previous value of the
        parameter or False if it did not exist."*"""
        # ``search`` y ``create`` son de clase en este ORM y leen el entorno
        # de los canales; entrar en ``self.env`` les pasa el ``sudo()`` del
        # llamador, como el ``self.search``/``self.create`` de la fuente. El
        # arreglo general es el sucesor ``create-returns-caller-env-0397``.
        with self.env:
            param = self.search([('key', '=', key)])
            if param:
                old = param.value
                if value is not False and value is not None:
                    if str(value) != old:
                        param.write({'value': value})
                else:
                    param.unlink()
                return old
            else:
                if value is not False and value is not None:
                    self.create({'key': key, 'value': value})
                return False

    @api.model_create_multi
    @classmethod
    def create(cls, vals_list):
        """≙ ``create`` (``:106-108``)."""
        env().registry.clear_cache('stable')
        return super().create(vals_list)

    def write(self, vals):
        """≙ ``write`` (``:110-116``)."""
        if 'key' in vals:
            illegal = _default_parameters.keys() & set(self.mapped('key'))
            if illegal:
                raise ValidationError(self.env._(
                    "You cannot rename config parameters with keys %s",
                    ', '.join(illegal)))
        self.env.registry.clear_cache('stable')
        return super().write(vals)

    def unlink(self):
        """≙ ``unlink`` (``:118-120``)."""
        self.env.registry.clear_cache('stable')
        return super().unlink()

    @api.ondelete(at_uninstall=False)
    def unlink_default_parameters(self):
        """≙ ``unlink_default_parameters`` (``:122-125``)."""
        for record in self.filtered(
                lambda p: p.key in _default_parameters.keys()):
            raise ValidationError(self.env._(
                "You cannot delete the %s record.", record.key))


def _clear_caches_after_unlink(sender, instance, using, **kwargs):
    """Vacía la familia ``stable`` del registro de la base de la fila.

    Va en ``post_delete``: Django emite la señal también por cada fila de un
    ``QuerySet.delete()``, que no pasa por :meth:`SystemParameter.unlink`.
    """
    registry.registry_of_row(instance, using).clear_cache('stable')


django_models.signals.post_delete.connect(
    _clear_caches_after_unlink, sender=SystemParameter,
    dispatch_uid='ir_config_parameter_unlink_caches')
