"""``ir.sequence`` / ``ir.sequence.date_range`` — el generador de numeración.

Adaptación fiel de ``odoo19c: odoo/addons/base/models/ir_sequence.py`` (LGPL-3,
copia + adaptación con atribución). Es la **estructura de control** de la
numeración: prefijo y sufijo interpolados por fecha, relleno con ceros, paso de
incremento, ámbito por empresa, y subsecuencias por rango de fecha — que es lo
que hace que un folio reinicie al cambiar el ejercicio.

Las dos implementaciones de la fuente, y por qué importan
---------------------------------------------------------

``standard``
    Una **secuencia nativa de PostgreSQL** por cada ``ir.sequence``, con nombre
    ``ir_sequence_%03d``. ``nextval()`` es atómico y no bloquea, así que dos
    peticiones concurrentes reciben números distintos sin esperarse. A cambio
    **deja huecos**: una transacción que aborta se lleva su número.

``no_gap``
    El contador vive en la fila y se incrementa bajo ``SELECT … FOR UPDATE
    NOWAIT``. No deja huecos, y por eso serializa: la segunda petición espera o
    falla. Más lento, y es el que exige la autoridad fiscal cuando la
    numeración debe ser continua.

DIVERGENCIA RETIRADA, no heredada
----------------------------------

La versión anterior de este archivo declaraba:

    *"la variante PostgreSQL-sequence de Odoo (``_predict_nextval``) no aplica
    en MariaDB — el contador vive en la fila"*

Eso describía un motor que este proyecto **ya no usa**: ADR-028 fija PostgreSQL
desde 2026-08-06, y las secuencias nativas están disponibles. La divergencia se
retira y las seis funciones de módulo de la fuente se portan enteras. Ver
:ref:`h-api-792`.

Su consecuencia era peor que la ausencia: ``get_next`` hacía leer-modificar-
escribir **sin ningún candado**, así que dos llamadas concurrentes devolvían el
mismo número. Ni ``standard`` (que no lo necesita, porque delega en el motor)
ni ``no_gap`` (que lo necesita y no lo tenía).

El log-access, y qué mitad de él existe aquí
---------------------------------------------

La fuente **no** declara ``_log_access = False`` en ninguna de las dos clases,
así que su ORM les añade las cuatro columnas de auditoría
(``create_uid``/``create_date``/``write_uid``/``write_date``). Hasta la tarea
**#40** ninguna de las dos las llevaba, y la divergencia estaba declarada con
su sucesor: añadir una columna con ``auto_now_add`` a una tabla viva bloquea
``makemigrations`` en su cuestionario, y la conducta correcta es una migración
escrita a mano con su ``default``, no responderlo. Es lo que hace
``base.0045_ir_sequence_audit_columns``.

Ahora las dos heredan ``TimeStampedModel``, que es la forma que este árbol
adoptó del log-access. Trae **dos** columnas —``create_date``/``write_date``,
≙ ``create_date``/``write_date``— y no cuatro: las de **quién**
(``create_uid``/``write_uid``) no existen en **ningún** modelo del proyecto
(medido: ``grep -rln "create_uid = fields" src/ addons/`` → 0). Esa mitad es
una divergencia **del mixin**, no de estas dos tablas, y ya está declarada como
alternativa diferida en DEC-09 de
``adoptar-arquitectura-server-service-odoo`` — la auto-inyección en la capa
``orm/``, que es donde la referencia la pone.
"""
import logging
from datetime import datetime, timedelta

from django.db import connection, models as django_models
from django.utils import timezone

from addons.base.models.timestamped_mixin import TimeStampedModel

import api
import fields
import models
from exceptions import UserError
from orm.environments import context_scope, get_context

_logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Las seis funciones de módulo de la fuente (``:13-80``)
# ---------------------------------------------------------------------------

def _create_sequence(seq_name, number_increment, number_next):
    """≙ ``_create_sequence`` (``odoo19c: ir_sequence.py:13-18``).

    ``CREATE SEQUENCE`` no admite parámetros para el nombre, así que el
    identificador se compone. **No es inyección**: el nombre lo produce
    ``'ir_sequence_%03d' % pk``, con un entero de la propia base.
    """
    if number_increment == 0:
        raise UserError('El paso no puede ser cero.')
    with connection.cursor() as cursor:
        cursor.execute(
            f'CREATE SEQUENCE {connection.ops.quote_name(seq_name)} '
            f'INCREMENT BY %s START WITH %s',
            [number_increment, number_next])


def _drop_sequences(seq_names):
    """≙ ``_drop_sequences`` (``:21-28``).

    ``RESTRICT`` es el default y se escribe igual que en la fuente, con su
    comentario: impide soltar la secuencia si algún objeto depende de ella.
    """
    if not seq_names:
        return
    names = ', '.join(connection.ops.quote_name(n) for n in seq_names)
    with connection.cursor() as cursor:
        cursor.execute(f'DROP SEQUENCE IF EXISTS {names} RESTRICT')


def _alter_sequence(seq_name, number_increment=None, number_next=None):
    """≙ ``_alter_sequence`` (``:31-49``).

    La guarda de la fuente se conserva verbatim en su intención: si la
    secuencia todavía no existe estamos dentro de ``create()`` y se ignora,
    porque se creará después.
    """
    if number_increment == 0:
        raise UserError('El paso no puede ser cero.')
    with connection.cursor() as cursor:
        cursor.execute(
            'SELECT relname FROM pg_class'
            ' WHERE relkind = %s AND relname = %s'
            '   AND relnamespace = current_schema::regnamespace',
            ['S', seq_name])
        if not cursor.fetchone():
            return
        partes = [f'ALTER SEQUENCE {connection.ops.quote_name(seq_name)}']
        args = []
        if number_increment is not None:
            partes.append('INCREMENT BY %s')
            args.append(number_increment)
        if number_next is not None:
            partes.append('RESTART WITH %s')
            args.append(number_next)
        cursor.execute(' '.join(partes), args)


def _select_nextval(seq_name):
    """≙ ``_select_nextval`` (``:52-54``)."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT nextval(%s)', [seq_name])
        return cursor.fetchone()[0]


def _update_nogap(self, number_increment):
    """≙ ``_update_nogap`` (``:57-63``) — el candado de la variante sin huecos.

    ``FOR UPDATE NOWAIT`` es la mitad del mecanismo: sin él, dos transacciones
    leen el mismo ``number_next`` y devuelven el mismo número. ``NOWAIT`` hace
    que la segunda **falle** en vez de esperar, que es la decisión de la
    fuente: en una numeración sin huecos, esperar es peor que reintentar.

    Como en la fuente, se vuelca lo pendiente antes de leer y se invalida la
    caché del registro después del ``UPDATE`` crudo; el número devuelto es el
    que el registro leyó tras el volcado.
    """
    self.flush_recordset(['number_next'])
    number_next = self.number_next
    tabla = connection.ops.quote_name(self._meta.db_table)
    with connection.cursor() as cursor:
        cursor.execute(
            f'SELECT number_next FROM {tabla} WHERE id=%s FOR UPDATE NOWAIT',
            [self.id])
        cursor.execute(
            f'UPDATE {tabla} SET number_next=number_next+%s WHERE id=%s ',
            [number_increment, self.id])
    self.invalidate_recordset(['number_next'])
    return number_next


def _predict_nextval(seq_id):
    """≙ ``_predict_nextval`` (``:65-80``): el próximo valor sin consumirlo.

    El comentario de la fuente explica por qué no usa ``currval()``: exige una
    llamada previa a ``nextval()`` en la misma sesión. Se lee de
    ``pg_sequences``, y la rama de ``server_version < 100000`` de la fuente
    **no se porta**: el mínimo efectivo de este proyecto es PostgreSQL 14
    (``docs: adr-028``), así que esa rama no tiene entorno donde ejercerse.
    """
    seq_name = f'ir_sequence_{seq_id}'
    with connection.cursor() as cursor:
        cursor.execute(
            'SELECT last_value,'
            ' (SELECT increment_by FROM pg_sequences WHERE sequencename = %s),'
            f' is_called FROM {connection.ops.quote_name(seq_name)}',
            [seq_name])
        last_value, increment_by, is_called = cursor.fetchone()
    if is_called:
        return last_value + increment_by
    # La secuencia acaba de recibir RESTART: el próximo será last_value.
    return last_value


class IrSequence(models.BaseModel, TimeStampedModel):
    """``ir.sequence`` — ≙ ``IrSequence`` (``odoo19c: ir_sequence.py:85-292``).

    Docstring de la fuente, verbatim: *"The sequence model allows to define and
    use so-called sequence objects. Such objects are used to generate unique
    identifiers in a transaction-safe way."*
    """

    _name = 'ir.sequence'
    _description = 'Sequence'
    _order = 'name, id'
    #: La fuente lo declara ``False``: una secuencia NO se manipula con
    #: privilegio elevado desde un comando, porque su número es un hecho
    #: contable.
    _allow_sudo_commands = False

    IMPLEMENTATIONS = [('standard', 'Standard'), ('no_gap', 'No gap')]

    name = fields.Char(
        max_length=128, help_text='Odoo name.')
    code = fields.Char(
        max_length=64, blank=True, default='',
        help_text='Odoo code ("Sequence Code").')
    implementation = fields.Char(
        max_length=16, choices=IMPLEMENTATIONS, default='standard',
        help_text='Odoo implementation. "no_gap" garantiza que no falte '
                  'ningún número; es más lento que "standard".')
    active = fields.Boolean(default=True, help_text='Odoo active.')
    prefix = fields.Char(
        max_length=128, blank=True, default='',
        help_text='Odoo prefix — interpolable por fecha.')
    suffix = fields.Char(
        max_length=128, blank=True, default='',
        help_text='Odoo suffix — interpolable por fecha.')
    number_next = fields.Integer(
        default=1, help_text='Odoo number_next ("Next Number").')
    #: ≙ ``number_next_actual`` (``:141-144``): calculado con ``inverse``,
    #: sin almacenar.
    number_next_actual = fields.Integer(
        compute='_get_number_next_actual', inverse='_set_number_next_actual',
        string='Actual Next Number',
        help="Next number that will be used. This number can be incremented "
             "frequently so the displayed value might already be obsolete")
    number_increment = fields.Integer(
        default=1, help_text='Odoo number_increment ("Step").')
    padding = fields.Integer(
        default=0, help_text='Odoo padding ("Sequence Size") — ceros a la '
                             'izquierda.')
    use_date_range = fields.Boolean(
        default=False, help_text='Odoo use_date_range — subsecuencias por '
                                 'rango de fecha.')
    company = fields.Many2one(
        'base.ResCompany', on_delete=models.SET_NULL, related_name='sequences',
        null=True, blank=True, help_text='Odoo company_id.')
    date_range_ids = fields.One2many(
        'ir.sequence.date_range', 'sequence', string='Subsequences')

    class Meta:
        db_table = 'ir_sequence'
        ordering = ['name', 'id']
        verbose_name = 'Secuencia'
        verbose_name_plural = 'Secuencias'

    def __str__(self):
        return f'{self.name}{" [" + self.code + "]" if self.code else ""}'

    def _get_number_next_actual(self):
        """≙ ``_get_number_next_actual`` (``:98-108``).

        Docstring de la fuente, verbatim: *"Return number from ir_sequence row
        when no_gap implementation, and number from postgres sequence when
        standard implementation."*
        """
        for seq in self:
            if not seq.id:
                seq.number_next_actual = 0
            elif seq.implementation != 'standard':
                seq.number_next_actual = seq.number_next
            else:
                seq_id = '%03d' % seq.id
                seq.number_next_actual = _predict_nextval(seq_id)

    def _set_number_next_actual(self):
        """≙ ``_set_number_next_actual`` (``:110-113``)."""
        for seq in self:
            seq.write({'number_next': seq.number_next_actual or 1})

    @api.model_create_multi
    @classmethod
    def create(cls, vals_list):
        """≙ ``create`` (``:155-163``).

        Docstring de la fuente, verbatim: *"Create a sequence, in
        implementation == standard a fast gaps-allowed PostgreSQL sequence is
        used."* El ``or 1`` es el de la fuente: un paso cero se acepta al
        crear y la secuencia nativa avanza de uno en uno.
        """
        seqs = super().create(vals_list)
        for seq in seqs:
            if seq.implementation == 'standard':
                _create_sequence(
                    'ir_sequence_%03d' % seq.id, seq.number_increment or 1,
                    seq.number_next or 1)
        return seqs

    def unlink(self):
        """≙ ``unlink`` (``:165-167``)."""
        _drop_sequences(['ir_sequence_%03d' % x.id for x in self])
        return super().unlink()

    def write(self, vals):
        """≙ ``write`` (``:169-198``): los cuatro casos de la fuente.

        *"4 cases: we test the previous impl. against the new one."*
        """
        new_implementation = vals.get('implementation')
        for seq in self:
            # 4 cases: we test the previous impl. against the new one.
            i = vals.get('number_increment', seq.number_increment)
            n = vals.get('number_next', seq.number_next)
            if seq.implementation == 'standard':
                if new_implementation in ('standard', None):
                    # Implementation has NOT changed.
                    # Only change sequence if really requested.
                    if vals.get('number_next'):
                        _alter_sequence(
                            'ir_sequence_%03d' % seq.id, number_next=n)
                    if seq.number_increment != i:
                        _alter_sequence(
                            'ir_sequence_%03d' % seq.id, number_increment=i)
                        seq.date_range_ids._alter_sequence(
                            number_increment=i)
                else:
                    _drop_sequences(['ir_sequence_%03d' % seq.id])
                    for sub_seq in seq.date_range_ids:
                        _drop_sequences([
                            'ir_sequence_%03d_%03d' % (seq.id, sub_seq.id)])
            else:
                if new_implementation in ('no_gap', None):
                    pass
                else:
                    _create_sequence('ir_sequence_%03d' % seq.id, i, n)
                    for sub_seq in seq.date_range_ids:
                        _create_sequence(
                            'ir_sequence_%03d_%03d' % (seq.id, sub_seq.id),
                            i, n)
        res = super().write(vals)
        # DLE P179
        self.flush_model(vals.keys())
        return res

    @api.model
    def _get_current_sequence(self, sequence_date=None):
        """≙ ``_get_current_sequence`` (``:115-128``).

        Docstring de la fuente, verbatim: *"Returns the object on which we can
        find the number_next to consider for the sequence. It could be an
        ir.sequence or an ir.sequence.date_range depending if use_date_range is
        checked or not. This function will also create the
        ir.sequence.date_range if none exists yet for today"*.
        """
        if not self.use_date_range:
            return self
        sequence_date = sequence_date or timezone.now().date()
        seq_date = self.env['ir.sequence.date_range'].search(
            [('sequence', '=', self.id), ('date_from', '<=', sequence_date),
             ('date_to', '>=', sequence_date)], limit=1)
        if seq_date:
            return seq_date[0]
        # no date_range sequence was found, we create a new one
        return self._create_date_range_seq(sequence_date)

    def _next_do(self):
        """≙ ``_next_do`` (``:200-205``)."""
        if self.implementation == 'standard':
            number_next = _select_nextval('ir_sequence_%03d' % self.id)
        else:
            number_next = _update_nogap(self, self.number_increment)
        return self.get_next_char(number_next)

    def _get_prefix_suffix(self, date=None, date_range=None):
        """≙ ``_get_prefix_suffix`` (``:206-236``).

        Los **quince** tokens de la fuente, cada uno en sus tres formas
        (``x``, ``range_x``, ``current_x``) — cuarenta y cinco claves. La
        versión anterior portaba siete en una sola forma, y un prefijo que
        usara ``%(isoweek)s`` reventaba con ``KeyError``.

        El segundo canal de la fecha es el **contexto**, igual que en la
        fuente: ``date or self.env.context.get('ir_sequence_date')``. Aquí ese
        ``env.context`` es ``orm.environments.get_context()`` (DEC-AISL-04,
        tercer eje) — el mecanismo existe, así que la firma de la fuente se
        porta tal cual en vez de ensanchar la de ``get_next_char``.
        """
        contexto = get_context()
        ahora = rango = efectiva = timezone.localtime()
        date = date or contexto.get('ir_sequence_date')
        date_range = date_range or contexto.get('ir_sequence_date_range')
        if date is not None:
            efectiva = date if isinstance(date, datetime) else (
                datetime.combine(date, datetime.min.time()))
        if date_range is not None:
            rango = date_range if isinstance(date_range, datetime) else (
                datetime.combine(date_range, datetime.min.time()))

        formatos = {
            'year': '%Y', 'month': '%m', 'day': '%d', 'y': '%y', 'doy': '%j',
            'woy': '%W', 'weekday': '%w', 'h24': '%H', 'h12': '%I',
            'min': '%M', 'sec': '%S',
            'isoyear': '%G', 'isoy': '%g', 'isoweek': '%V',
        }
        tokens = {}
        for clave, formato in formatos.items():
            tokens[clave] = efectiva.strftime(formato)
            tokens['range_' + clave] = rango.strftime(formato)
            tokens['current_' + clave] = ahora.strftime(formato)

        try:
            prefijo = (self.prefix % tokens) if self.prefix else ''
            sufijo = (self.suffix % tokens) if self.suffix else ''
        except (ValueError, TypeError, KeyError):
            raise UserError(
                f'Prefijo o sufijo inválido en la secuencia «{self.name}».')
        return prefijo, sufijo

    def get_next_char(self, number_next):
        """≙ ``get_next_char`` (``:238-240``).

        Firma de la fuente, un solo argumento: la fecha del rango **no** viaja
        por parámetro sino por el contexto que fija ``_next``.
        """
        prefijo, sufijo = self._get_prefix_suffix()
        return prefijo + '%%0%sd' % self.padding % number_next + sufijo

    def _create_date_range_seq(self, date):
        """≙ ``_create_date_range_seq`` (``:244-259``).

        El año natural como rango por defecto, **recortado** por los rangos
        vecinos: si ya existe uno que empieza después, éste termina el día
        anterior; si existe uno que termina antes, éste empieza el día
        siguiente. Es lo que impide que dos rangos se solapen.
        """
        if isinstance(date, datetime):
            date = date.date()
        year = date.strftime('%Y')
        date_from = datetime.strptime(f'{year}-01-01', '%Y-%m-%d').date()
        date_to = datetime.strptime(f'{year}-12-31', '%Y-%m-%d').date()
        date_range = self.env['ir.sequence.date_range'].search(
            [('sequence', '=', self.id), ('date_from', '>=', date),
             ('date_from', '<=', date_to)], order='date_from desc', limit=1)
        if date_range:
            date_to = date_range.date_from + timedelta(days=-1)
        date_range = self.env['ir.sequence.date_range'].search(
            [('sequence', '=', self.id), ('date_to', '>=', date_from),
             ('date_to', '<=', date)], order='date_to desc', limit=1)
        if date_range:
            date_from = date_range.date_to + timedelta(days=1)
        seq_date_range = self.env['ir.sequence.date_range'].sudo().create({
            'date_from': date_from,
            'date_to': date_to,
            'sequence': self.id,
        })
        return seq_date_range

    def _next(self, sequence_date=None):
        """≙ ``_next`` (``:261-271``).

        Docstring de la fuente, verbatim: *"Returns the next number in the
        preferred sequence in all the ones given in self."* Las dos fechas
        viajan por el contexto, como allá. El rango se busca por la fecha del
        día porque sus columnas son ``Date``.
        """
        if not self.use_date_range:
            return self._next_do()
        # date mode
        dt = sequence_date or get_context().get(
            'ir_sequence_date', timezone.now())
        the_date = dt.date() if isinstance(dt, datetime) else dt
        seq_date = self.env['ir.sequence.date_range'].search(
            [('sequence', '=', self.id), ('date_from', '<=', the_date),
             ('date_to', '>=', the_date)], limit=1)
        if not seq_date:
            seq_date = self._create_date_range_seq(the_date)
        ir_sequence_date = (dt.replace(tzinfo=None)
                            if isinstance(dt, datetime) else dt)
        with context_scope(ir_sequence_date_range=seq_date.date_from,
                           ir_sequence_date=ir_sequence_date):
            return seq_date._next()

    def next_by_id(self, sequence_date=None):
        """≙ ``next_by_id`` (``:273-276``).

        Docstring de la fuente, verbatim: *"Draw an interpolated string using
        the specified sequence."*
        """
        self.browse().check_access('read')
        return self._next(sequence_date=sequence_date)

    @api.model
    def next_by_code(self, sequence_code, sequence_date=None):
        """≙ ``next_by_code`` (``:278-292``).

        Docstring de la fuente, verbatim: *"Draw an interpolated string using
        a sequence with the requested code. If several sequences with the
        correct code are available to the user (multi-company cases), the one
        from the user's current company will be used."*

        Sin secuencia, la fuente devuelve ``False``; aquí ``None``, el vacío
        tipado de este stack (:ref:`h-api-590`).
        """
        self.browse().check_access('read')
        company = self.env.company
        company_id = company.id if company else False
        # ≙ ``order='company_id'``: con el dominio acotado a la empresa y a
        # las globales, la de la empresa queda primera porque el nulo va al
        # final. Ordenar por la empresa resuelve el ``_order`` de
        # ``res.company`` (``'sequence, name'``), y su ``name`` llega por
        # delegación, que el orden del puerto aún no sigue
        # (sucesor ``order-by-delegated-comodel-field-0397``); el orden estable
        # sobre el ``_order`` propio da el mismo primer elemento.
        seq_ids = self.search(
            [('code', '=', sequence_code),
             ('company', 'in', [company_id, False])]).sorted(
                 key=lambda seq: not seq.company)
        if not seq_ids:
            _logger.debug(
                "No ir.sequence has been found for code '%s'. Please make "
                "sure a sequence is set for current company.", sequence_code)
            return None
        seq_id = seq_ids[0]
        return seq_id._next(sequence_date=sequence_date)


class IrSequenceDateRange(models.BaseModel, TimeStampedModel):
    """``ir.sequence.date_range`` — ≙ ``IrSequenceDate_Range`` (``:295-376``).

    La subsecuencia por rango: lo que hace que un folio reinicie al cambiar el
    ejercicio en vez de seguir corriendo. Su número vive aparte del de la
    secuencia madre, y con ``standard`` tiene su **propia** secuencia nativa,
    ``ir_sequence_%03d_%03d``.
    """

    _name = 'ir.sequence.date_range'
    _description = 'Sequence Date Range'
    _rec_name = 'sequence_id'
    _allow_sudo_commands = False

    date_from = fields.Date(help_text='Odoo date_from ("From").')
    date_to = fields.Date(help_text='Odoo date_to ("To").')
    sequence = fields.Many2one(
        'base.IrSequence', null=False, on_delete=models.CASCADE,
        related_name='+',
        help_text='Odoo sequence_id ("Main Sequence").')
    number_next = fields.Integer(
        default=1, help_text='Odoo number_next ("Next Number").')
    #: ≙ ``number_next_actual`` (``:331-334``): calculado con ``inverse``.
    number_next_actual = fields.Integer(
        compute='_get_number_next_actual', inverse='_set_number_next_actual',
        string='Actual Next Number',
        help="Next number that will be used. This number can be incremented "
             "frequently so the displayed value might already be obsolete")

    class Meta:
        db_table = 'ir_sequence_date_range'
        ordering = ['date_from', 'id']
        verbose_name = 'Rango de secuencia'
        verbose_name_plural = 'Rangos de secuencia'
        constraints = [
            # ≙ ``_unique_range_per_sequence`` (``:301-304``), con su nombre
            # conservado. Es un objeto de tabla de 19, y su hogar aquí es
            # ``Meta.constraints`` (``atributos-de-clase-de-modelo.md``).
            django_models.UniqueConstraint(
                fields=['sequence', 'date_from', 'date_to'],
                name='unique_range_per_sequence',
                violation_error_message='No se pueden crear dos rangos de '
                                        'fecha iguales para la misma '
                                        'secuencia.'),
        ]

    def __str__(self):
        return f'{self.sequence_id} [{self.date_from} … {self.date_to}]'

    def _get_number_next_actual(self):
        """≙ ``_get_number_next_actual`` (``:306-314``).

        Docstring de la fuente, verbatim: *"Return number from ir_sequence row
        when no_gap implementation, and number from postgres sequence when
        standard implementation."*
        """
        for seq in self:
            if seq.sequence.implementation != 'standard':
                seq.number_next_actual = seq.number_next
            else:
                seq_id = '%03d_%03d' % (seq.sequence.id, seq.id)
                seq.number_next_actual = _predict_nextval(seq_id)

    def _set_number_next_actual(self):
        """≙ ``_set_number_next_actual`` (``:316-318``)."""
        for seq in self:
            seq.write({'number_next': seq.number_next_actual or 1})

    @classmethod
    def default_get(cls, fields):
        """≙ ``default_get`` (``:320-325``)."""
        result = super().default_get(fields)
        if 'number_next_actual' in fields:
            result['number_next_actual'] = 1
        return result

    def _next(self):
        """≙ ``_next`` (``:336-341``) — firma de la fuente, sin argumentos.

        El número sale de **su** secuencia nativa, y el formato lo pone la
        madre: ``get_next_char`` es de ``ir.sequence``. Las fechas con que se
        interpola el prefijo llegan por el contexto que fijó
        ``IrSequence._next``.
        """
        if self.sequence.implementation == 'standard':
            number_next = _select_nextval(
                'ir_sequence_%03d_%03d' % (self.sequence.id, self.id))
        else:
            number_next = _update_nogap(self, self.sequence.number_increment)
        return self.sequence.get_next_char(number_next)

    def _alter_sequence(self, number_increment=None, number_next=None):
        """≙ ``_alter_sequence`` (``:343-346``): sobre el conjunto."""
        for seq in self:
            _alter_sequence(
                'ir_sequence_%03d_%03d' % (seq.sequence.id, seq.id),
                number_increment=number_increment, number_next=number_next)

    @api.model_create_multi
    @classmethod
    def create(cls, vals_list):
        """≙ ``create`` (``:348-356``).

        Docstring de la fuente, verbatim: *"Create a sequence, in
        implementation == standard a fast gaps-allowed PostgreSQL sequence is
        used."*
        """
        seqs = super().create(vals_list)
        for seq in seqs:
            main_seq = seq.sequence
            if main_seq.implementation == 'standard':
                # ≙ ``seq.number_next_actual or 1``: en la fuente es el valor
                # del alta (``default_get`` lo fija en 1) que el ``inverse``
                # acaba de escribir en ``number_next``. El alta del puerto no
                # pide default a un campo no almacenado
                # (sucesor ``add-missing-defaults-nonstored-0397``), y leer el
                # calculado consultaría una secuencia que aún no existe; se
                # lee el número que el ``inverse`` escribe.
                _create_sequence(
                    'ir_sequence_%03d_%03d' % (main_seq.id, seq.id),
                    main_seq.number_increment, seq.number_next or 1)
        return seqs

    def unlink(self):
        """≙ ``unlink`` (``:358-360``)."""
        _drop_sequences([
            'ir_sequence_%03d_%03d' % (x.sequence.id, x.id) for x in self])
        return super().unlink()

    def write(self, vals):
        """≙ ``write`` (``:362-376``)."""
        if vals.get('number_next'):
            seq_to_alter = self.filtered(
                lambda seq: seq.sequence.implementation == 'standard')
            seq_to_alter._alter_sequence(number_next=vals.get('number_next'))
        # DLE P179: el número siguiente se vuelca en la escritura y no antes
        # de cada lectura, porque cambiarlo es raro y leerlo, frecuente.
        res = super().write(vals)
        self.flush_model(vals.keys())
        return res
