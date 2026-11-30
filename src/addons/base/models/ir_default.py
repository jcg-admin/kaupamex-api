"""``ir.default`` — valores por defecto de campo por usuario/empresa (Odoo
``base``).

Portación de ``IrDefault`` (``odoo19c: odoo/addons/base/models/ir_default.py``)
— la estructura de control que persiste un valor por defecto, serializado en
JSON, para un campo de un modelo, opcionalmente acotado a un usuario y/o una
empresa, y opcionalmente condicionado.

Los doce símbolos de la fuente están **todos** portados (tarea #128). Hasta
este pase había cuatro, y los ocho restantes se declaraban fuera de alcance por
razones que ya no se sostenían — ver la sección de abajo.

Las dos adaptaciones de forma, y por qué
========================================

**1. ``field_id`` (FK a ``ir.model.fields``) se guarda como ``model`` +
``field`` (Char).** La fuente modela el campo objetivo con
``field_id = fields.Many2one('ir.model.fields', ...)``. Aquí el objetivo se
almacena como dos columnas de texto, mismo criterio que
``ir_filters.model_id``,
``ir_attachment.res_model``/``res_field`` e ``ir_cron.model_name``.

``ir.model.fields`` **sí existe** en este árbol desde el porte de
``ir_model.py`` (medido: ``grep -rn "^class IrModelFields\b" src/`` → 1 clase),
así que la conversión a FK real es posible y su desenlace es la tarea **#257**.
El precedente que esta frase citaba —``ir_filters.action_id``— **ya no
difiere**: se convirtió en ``base/migrations/0077`` (:ref:`h-api-982`), y con
él cae «va en su propio pase» como razón.

Consecuencia para los métodos que la fuente resuelve por la FK: aquí el tipo,
la relación y el modelo del campo se **introspeccionan del registro de Django**
(``apps.get_model(model)._meta.get_field(field)``), que es la misma información
por otra vía. Es lo que hacen ``_check_json_format``, ``discard_records`` y
``_get_field_column_fallbacks``.

**2. ``json_value`` es ``Text``, no ``Char``.** La fuente declara
``fields.Char(...)`` **sin** ``size``, que en PostgreSQL es una columna sin
límite. ``CharField`` de Django exige ``max_length``, y uno acotado truncaría
en
silencio un JSON de estructura grande. Mismo criterio que
``ir_filters.domain``.

La precedencia se resuelve en Python, y ya no por el motor
==========================================================

La fuente ordena con ``ORDER BY d.user_id, d.company_id, d.id`` y confía en que
PostgreSQL ponga los ``NULL`` al final en ``ASC``, de modo que lo específico
salga primero. Aquí la prioridad se calcula por fila.

> **Corregido.** Este párrafo justificaba la divergencia diciendo que *"MariaDB
> ordena NULL al PRINCIPIO"*. El motor es PostgreSQL desde ADR-028, así que esa
> razón **caducó con su mecanismo**. Lo que sostiene la divergencia hoy es otra
> cosa, y es más débil: calcular la prioridad por fila no depende de una
> garantía del motor y se lee igual en los dos métodos que la usan
> (``_get_model_defaults`` y ``_get``). Volver al ``ORDER BY`` de la fuente
> sería igual de correcto contra PostgreSQL — es una decisión de forma, no una
> imposición del stack, y así queda declarada.

Lo que se construyó en este pase — y las razones que ya no valían
=================================================================

- **``_check_json_format``** — decía *"sin ese registro no hay de dónde
  introspectar el tipo declarado"*. Falso por dos vías: ``ir.model.fields``
  existe, y el registro de Django siempre estuvo ahí. Construido con
  ``apps.get_model``.
- **``_check_accessible_field_id``** — decía *"la autorización de este proyecto
  es DRF ``HasCapability`` a nivel de vista"*. Eso describe **otra** capa: la
  ACL de modelo y las reglas de fila se adoptaron en la tarea #93
  (``_check_access``, ``check_access``), y ``_check_field_access`` vive en
  ``orm/models.py``. Construido.
- **``create``/``write``/``unlink``** — decían que la invalidación de caché
  *"no tiene equivalente en este monolito"*. Lo tiene: ``registry.clear_cache``
  existe desde ``api@c636e68c`` y ``set_default`` ya lo llamaba. Construidos, y
  además ``save``/``delete`` invalidan — son el camino de escritura real de
  Django, y dejarlos fuera habría hecho que la guarda se saltara sin que nadie
  lo notara.
- **``discard_records``/``discard_values``** — su razón era *"no aplican sin
  esos conceptos"*, nombrando los campos dependientes de empresa; el concepto
  se construyó en la tarea #111. Construidos.
- **``_get_field_column_fallbacks``/``_evaluate_condition_with_fallback``** —
  el segundo exigía ``filtered_domain``, que **no existía** en el árbol. Ya
  existe: se construyó en este mismo pase (``orm/models.py``,
  ``orm/domains.py::_as_predicate``, ``orm/fields.py::filter_function``).
- **``set``/``_get``** — existían con los nombres ``set_default``/
  ``get_default``. Renombrados a los de la fuente: el guion bajo de ``_get`` es
  el contrato (``porte-completo-no-parcial.md``), y ``set_default`` publicaba
  como API un nombre que la fuente no tiene.

Cross-app: ``user`` → ``settings.AUTH_USER_MODEL`` (Odoo ``user_id``, NULL =
default para todos los usuarios). ``company`` → ``base.ResCompany`` (Odoo
``company_id``, NULL = default para todas las empresas).
"""

import json
from datetime import date

from django.conf import settings

import api
import fields
import models
from addons.base.models.ir_model import IrModelFields
from addons.base.models.timestamped_mixin import TimeStampedModel
from exceptions import ValidationError
from orm import registry
from orm.domains import Domain
from orm.environments import env, get_current_company
from orm.models import filtered_domain
from orm.utils import SUPERUSER_ID, parse_field_expr
from tools.cache import ormcache
from tools.sql import SQL


class IrDefault(models.BaseModel, TimeStampedModel):
    """``ir.default`` — valores por defecto definidos por el usuario.

    ≙ ``odoo19c: odoo/addons/base/models/ir_default.py:13-252``. Docstring de
    la fuente, verbatim: *"User-defined default values for fields."* Diseño:
    ``designs/basemodel-adoption-ir-default.md``.
    """

    _name = 'ir.default'
    _description = 'Default Values'
    _rec_name = 'field_id'
    _allow_sudo_commands = False

    field_id = fields.Many2one(
        IrModelFields, string='Field', null=False, ondelete='cascade',
        db_index=True, related_name='ir_defaults', db_column='field_id')
    user_id = fields.Many2one(
        settings.AUTH_USER_MODEL, string='User', db_column='user_id',
        ondelete='cascade', null=True, blank=True, db_index=True,
        related_name='ir_defaults',
        help='If set, action binding only applies for this user.')
    company_id = fields.Many2one(
        'base.ResCompany', string='Company', db_column='company_id',
        ondelete='cascade', null=True, blank=True, db_index=True,
        related_name='ir_defaults',
        help='If set, action binding only applies for this company')
    condition = fields.Char(
        string='Condition', max_length=256, null=True, blank=True,
        help='If set, applies the default upon condition.')
    #: ``Char`` sin tamaño en la fuente, que en PostgreSQL es una columna sin
    #: límite; ``CharField`` exige ``max_length``, así que la forma sin límite
    #: aquí es ``Text``.
    json_value = fields.Text(
        string='Default Value (JSON format)', null=False)

    class Meta:
        db_table = 'ir_default'
        ordering = ['id']
        verbose_name = 'Valor por defecto'
        verbose_name_plural = 'Valores por defecto'

    @api.constrains('json_value', 'field_id')
    def _check_json_format(self):
        """≙ ``_check_json_format`` (``:29-42``)."""
        for record in self:
            field_row = record.sudo().field_id
            model_name = field_row.model
            model = self.env[model_name]
            field = model._fields[field_row.name]
            try:
                value = json.loads(record.json_value)
                field.convert_to_cache(value, model)
            except json.JSONDecodeError:
                raise ValidationError(
                    'Formato JSON inválido en el valor por defecto.')
            except Exception:  # como la fuente: cualquier fallo de conversión
                raise ValidationError(
                    'Valor inválido en el campo de valor por defecto. Se '
                    f'esperaba el tipo {field_row.ttype!r} para '
                    f'{model_name}.{field_row.name}.')

    def _check_accessible_field_id(self):
        """≙ ``_check_accessible_field_id`` (``:44-52``).

        Comentario de la fuente, verbatim: *"using current environment as
        function is called after checking permissions on the record"*.
        """
        if self.env.su:
            return
        for record in self:
            if field_row := record.field_id:
                model = self.env[field_row.model]
                model._check_field_access(
                    model._fields[field_row.name], 'write')

    @api.model_create_multi
    @classmethod
    def create(cls, vals_list):
        """≙ ``create`` (``:54-61``). Comentario de la fuente, verbatim:
        *"invalidate all company dependent fields since their fallback value
        in cache may be changed"*."""
        current = env()
        current.invalidate_all()
        current.registry.clear_cache()
        new_defaults = super().create(vals_list)
        new_defaults._check_accessible_field_id()
        return new_defaults

    def write(self, vals):
        """≙ ``write`` (``:63-71``)."""
        if self:
            self.env.invalidate_all()
            self.env.registry.clear_cache()
        new_default = super().write(vals)
        self.check_access('write')
        self._check_accessible_field_id()
        return new_default

    def unlink(self):
        """≙ ``unlink`` (``:73-78``)."""
        if self:
            self.env.invalidate_all()
            self.env.registry.clear_cache()
        return super().unlink()

    @api.model
    def set(self, model_name, field_name, value, user_id=False,
            company_id=False, condition=False):
        """≙ ``set`` (``:80-138``). Docstring de la fuente, verbatim:

        *"Defines a default value for the given field. Any entry for the same
        scope (field, user, company) will be replaced. The value is encoded in
        JSON to be stored to the database."*

        :param user_id: ``False`` para todos los usuarios, ``True`` para el
            usuario actual, o un id de usuario.
        :param company_id: ``False`` para todas las empresas, ``True`` para la
            empresa actual, o un id de empresa.
        :param condition: condición opcional que acota el default; es una
            cadena opaca.
        """
        if user_id is True:
            user_id = self.env.uid
        if company_id is True:
            company_id = self.env.company_id

        # comprueba la coherencia de model_name, field_name y value
        try:
            model = self.env[model_name]
            field = model._fields[field_name]
            parsed = field.convert_to_cache(value, model)
            if field.type in ('date', 'datetime') and isinstance(value, date):
                value = field.to_string(value)
            json_value = json.dumps(value, ensure_ascii=False)
        except KeyError:
            raise ValidationError(
                f'Campo inválido {model_name}.{field_name}')
        except Exception:  # como la fuente: cualquier fallo de conversión
            raise ValidationError(
                f'Valor inválido para {model_name}.{field_name}: {value}')
        if field.type == 'integer' and not (-2**31 < parsed < 2**31 - 1):
            raise ValidationError(
                f'Valor inválido para {model_name}.{field_name}: {value} '
                'está fuera de rango (los enteros van de -2,147,483,648 a '
                '2,147,483,647)')

        # actualiza el default del mismo alcance, o crea uno
        field = self.env['ir.model.fields']._get(model_name, field_name)
        default = self.search([
            ('field_id', '=', field.id),
            ('user_id', '=', user_id),
            ('company_id', '=', company_id),
            ('condition', '=', condition),
        ], limit=1)
        if default:
            # Comentario de la fuente: "Avoid clearing the cache if nothing
            # changes".
            if default.json_value != json_value:
                default.write({'json_value': json_value})
        else:
            self.create({
                'field_id': field.id,
                'user_id': user_id,
                'company_id': company_id,
                'condition': condition,
                'json_value': json_value,
            })
        return True

    @api.model
    def _get(self, model_name, field_name, user_id=False, company_id=False,
             condition=False):
        """≙ ``_get`` (``:140-168``). Docstring de la fuente, verbatim:
        *"Return the default value for the given field, user and company, or
        ``None`` if no default is available."*"""
        if user_id is True:
            user_id = self.env.uid
        if company_id is True:
            company_id = self.env.company_id

        field = self.env['ir.model.fields']._get(model_name, field_name)
        default = self.search([
            ('field_id', '=', field.id),
            ('user_id', '=', user_id),
            ('company_id', '=', company_id),
            ('condition', '=', condition),
        ], limit=1)
        return json.loads(default.json_value) if default else None

    @api.model
    @ormcache('self.env.uid', 'self.env.company_id', 'model_name',
              'condition', cache='default')
    # Nota de la fuente sobre la invalidación: no hace falta al borrar un
    # campo, un usuario o una empresa, porque sus defaults ya no se piden.
    # Sólo cuando cambia la empresa de un usuario.
    def _get_model_defaults(self, model_name, condition=False):
        """≙ ``_get_model_defaults`` (``:170-203``). Docstring de la fuente,
        verbatim: *"Return the available default values for the given model
        (for the current user), as a dict mapping field names to values."*"""
        self.flush_model()
        # self.env.company está vacío cuando no hay usuario (controladores
        # con auth=None).
        condition_sql = (SQL('d.condition = %s', condition) if condition
                         else SQL('d.condition IS NULL'))
        rows = self.env.execute_query(SQL(
            """ SELECT f.name, d.json_value
                FROM ir_default d
                JOIN ir_model_fields f ON d.field_id=f.id
                WHERE f.model=%s
                    AND (d.user_id IS NULL OR d.user_id=%s)
                    AND (d.company_id IS NULL OR d.company_id=%s)
                    AND %s
                ORDER BY d.user_id, d.company_id, d.id
            """,
            model_name, self.env.uid, self.env.company_id,
            condition_sql,
        ))
        result = {}
        for name, json_value in rows:
            # se queda con el default de mayor prioridad de cada campo
            if name not in result:
                result[name] = json.loads(json_value)
        return result

    @api.model
    def discard_records(self, records):
        """≙ ``discard_records`` (``:205-214``). Docstring de la fuente,
        verbatim: *"Discard all the defaults of many2one fields using any of
        the given records."*"""
        json_vals = [json.dumps(id_) for id_ in records.ids]
        domain = [('field_id.ttype', '=', 'many2one'),
                  ('field_id.relation', '=', records._name),
                  ('json_value', 'in', json_vals)]
        return self.search(domain).unlink()

    @api.model
    def discard_values(self, model_name, field_name, values):
        """≙ ``discard_values`` (``:216-222``). Docstring de la fuente,
        verbatim: *"Discard all the defaults for any of the given values."*"""
        field = self.env['ir.model.fields']._get(model_name, field_name)
        json_vals = [json.dumps(value, ensure_ascii=False)
                     for value in values]
        domain = [('field_id', '=', field.id), ('json_value', 'in', json_vals)]
        return self.search(domain).unlink()

    @ormcache('model_name', 'field_name', cache='default')
    def _get_field_column_fallbacks(self, model_name, field_name):
        """≙ ``_get_field_column_fallbacks`` (``:224-235``)."""
        company_ids = self.env.execute_query(
            SQL('SELECT ARRAY_AGG(id) FROM res_company'))[0][0] or []
        field = self.env[model_name]._fields[field_name]
        self_super = self.with_user(SUPERUSER_ID)
        return json.dumps({
            id_: field.convert_to_column(
                self_super.with_company(id_)._get_model_defaults(
                    model_name).get(field_name),
                self_super.with_company(id_),
            )
            for id_ in company_ids
        })

    def _evaluate_condition_with_fallback(self, model_name, field_expr,
                                          operator, value):
        """≙ ``_evaluate_condition_with_fallback`` (``:237-252``). Docstring
        de la fuente, verbatim: *"when the field value of the condition is
        company_dependent without customization, evaluate if its fallback
        value will be kept by the condition; return True/False/None(for
        unknown)"*.

        DIVERGENCIA DE MECANISMO: la fuente siembra el respaldo con
        ``model.new(...)`` y filtra con ``record.filtered_domain``. Aquí
        ``filtered_domain`` sobre un registro de ``new()`` termina en
        ``browse`` de un ``NewId``, que este puerto no resuelve (medido: el
        alta de una cuenta contable, cuyo ``_search_code`` pasa por aquí,
        levanta ``TypeError``). El equivalente es una instancia sin guardar
        con el respaldo sembrado por el campo, filtrada con
        :func:`~orm.models.filtered_domain`. Sucesor:
        ``filtered-domain-on-new-records-0397``.
        """
        field_name, _property_name = parse_field_expr(field_expr)
        target_model = registry.model_by_key(model_name)
        target_field = target_model._meta.get_field(field_name)
        fallback = target_field.get_company_dependent_fallback(target_model())
        record = target_model()
        company_id = get_current_company()
        if company_id is not None:
            if hasattr(target_field, 'set_for_company'):
                target_field.set_for_company(record, company_id, fallback)
            else:
                setattr(record, field_name, fallback)
        try:
            return bool(
                filtered_domain([record], Domain(field_expr, operator, value)))
        except ValueError:
            return None


def _clear_caches_after_unlink(sender, instance, using, **kwargs):
    """≙ el vaciado de ``unlink`` en el registro de la base de la fila.

    Va en ``post_delete`` y no en ``delete()``: Django emite la señal también
    por cada fila de un ``QuerySet.delete()``, que no llama a ``delete()``.
    """
    registry.registry_of_row(instance, using).clear_cache('default')


models.signals.post_delete.connect(
    _clear_caches_after_unlink, sender=IrDefault,
    dispatch_uid='ir_default_unlink_caches')

