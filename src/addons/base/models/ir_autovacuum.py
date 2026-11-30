r"""``ir.autovacuum`` — barrido periódico de los métodos ``@api.autovacuum``.

Adaptación fiel de ``odoo/addons/base/models/ir_autovacuum.py``
(``odoo-tools@bf077302``, ``odoo19c:``). Es el colector que recorre el
registro de modelos buscando métodos decorados con ``@api.autovacuum`` y los
llama a todos, sin que cada uno necesite su propio cron.

Se preservan las tres decisiones de diseño de la referencia, porque cada una
resuelve un problema real y no son intercambiables:

1. **Barajar el orden en cada corrida** (``random.shuffle``). El comentario
   original lo dice: evita que un método que siempre falla o siempre tarda
   deje sin correr a los que van detrás.
2. **Cola con reencolado** (``collections.deque``). Un método puede devolver
   ``(hechos, restantes)``; si quedan restantes, vuelve al frente de la cola
   para continuar donde se quedó. Así un barrido grande avanza por lotes en
   vez de bloquear la corrida entera.
3. **Aislar el fallo de cada método** (``try/except`` + ``rollback``). Una
   excepción en uno no aborta el resto: se registra y se sigue. Sin esto el
   primer método roto cancelaría todos los demás.

**Divergencias, medidas.**

- El doble check de la referencia se porta entero desde la adopción de
  ``BaseModel`` (``designs/basemodel-adoption-ir-autovacuum.md``):
  ``self.env.is_admin()`` y ``self.env.context.get('cron_id')``, con
  ``AccessDenied``. El runner del cron puebla el contexto con
  ``context_scope``. La adaptación anterior lo
  declaraba como parámetro explícito y era **inalcanzable**: ``_callback``
  invoca ``method()`` sin argumentos, así que el barrido levantaba
  ``PermissionError`` en toda corrida programada. Ver :ref:`h-api-752`.
- ``self.env.values()`` (el registro de modelos de Odoo) →
  ``apps.get_models()``
  de Django, que es el registro equivalente.
- ``func(model)`` lo reparte :func:`_call_vacuum_method`: un método de
  instancia de un ``BaseModel`` recibe el recordset vacío, como allá; los
  ``classmethod`` que quedan en el árbol llegan ya ligados y se llaman sin
  argumento.
- ``self.env['ir.cron']._commit_progress()`` **SÍ se porta**, desde este pase.
  Este bullet decía que *"pertenece al runner del cron, que ``ir_cron.py``
  declara explícitamente como diferido"*; medido, ``ir_cron.py:62`` dice **"El
  runner del cron — PORTADO COMPLETO (2026-08-26)"** y ``_commit_progress``
  está en ``:1130``. Ver :ref:`h-api-984`.
- ``_gc_orm_signaling`` **SÍ se porta, desde este pase**. Este bullet decía
  *"no se porta TODAVÍA … no hay tablas que barrer; portarlo sería declarar una
  capacidad inexistente. Construir esas tablas es la tarea #256, y este método
  entra con ellas"*. Las tablas existen: las crea
  ``base/migrations/0085_orm_signaling_tables.py`` y las consume el eje de
  señalización de ``orm.registry`` (``setup_signaling``, ``get_sequences``,
  ``check_signaling``, ``signal_changes``). La declinación era correcta y su
  condición de cierre se cumplió, así que el método entra con ellas.

  El cero que la declinación citaba —el patrón anclado de ``db_table`` y de las
  dos declaraciones del eje— hoy mide **2**: las dos ``def`` de
  ``orm/registry.py``. Ese ascenso es exactamente lo que la cita prometía
  observar cuando el mecanismo llegara, así que la cita **se retira** en vez de
  actualizarse: un reclamo de cero cuya condición se cumplió ya no mide nada.

  Lo delató el gate ``check_stale_zero_claims``, no una relectura — un reclamo
  de cero es una afirmación fechada y el gate la re-ejecuta, que es la única
  razón por la que este método no se quedó declinado tras construir sus tablas.
"""

import collections
import inspect
import logging
import random
import time

from django.apps import apps
from django.db import transaction

from addons.base.models.ir_cron import IrCron
from exceptions import AccessDenied
from orm.decorators import autovacuum
from orm.environments import env
from orm.models import BaseModel
from orm.registry import signaling_table_names
from tools.sql import SQL

_logger = logging.getLogger(__name__)


def _call_vacuum_method(model, func):
    """Invoca un método ``@autovacuum`` como lo hace la fuente.

    La fuente llama ``func(self.env[model])``: el método recibe el recordset
    vacío del modelo y busca sobre él (``test_orm.autovacuumed._gc_simple``
    hace ``self.search(...).unlink()``). Un modelo de :class:`BaseModel`
    recibe aquí ese mismo recordset vacío; los ``classmethod`` del resto del
    árbol llegan ya ligados a su clase y se invocan sin argumento.

    Un método de instancia de un modelo que no es de ``BaseModel`` recibe la
    **clase**, que es lo que este árbol usa como «el modelo» (sus
    ``classmethod`` la reciben igual). Antes se llamaba sin argumento y
    levantaba ``TypeError``: ``IrActionsServerHistory._gc_histories`` nunca
    corría desde el cron.
    """
    if inspect.ismethod(func) or not _takes_self(func):
        return func()
    if isinstance(model, type) and issubclass(model, BaseModel):
        return func(model._from_ids(env(), (), ()))
    return func(model)


def _takes_self(func):
    """``True`` si la función declara un primer parámetro posicional."""
    parameters = list(inspect.signature(func).parameters.values())
    return bool(parameters) and parameters[0].kind in (
        inspect.Parameter.POSITIONAL_ONLY,
        inspect.Parameter.POSITIONAL_OR_KEYWORD)


def is_autovacuum(func):
    """¿``func`` es un método de autovacuum? — verbatim de la referencia."""
    return callable(func) and getattr(func, '_autovacuum', False)


class IrAutovacuum(BaseModel):
    """Colector del decorador ``@api.autovacuum`` (``ir.autovacuum``).

    ≙ ``class IrAutovacuum(models.AbstractModel)`` (``odoo19c: odoo/addons/
    base/models/ir_autovacuum.py:22-25``): un modelo **sin tabla** que sólo
    aporta comportamiento, pero que **sí está registrado por nombre**: su
    cron lo apunta con ``model_id ref="model_ir_autovacuum"``
    (``odoo19c: odoo/addons/base/data/ir_cron_data.xml:5``).

    ``Meta.managed = False`` es el mapeo declarado de ``_auto = False``
    (``atributos-de-clase-de-modelo.md``): Django lo registra y no le crea
    tabla. El cron ejecuta ``model._run_vacuum_cleaner()`` con
    ``model = env['ir.autovacuum']``, el recordset vacío. Ver
    :ref:`h-api-752`.
    """

    _name = 'ir.autovacuum'
    _description = 'Automatic Vacuum'

    class Meta:
        managed = False
        db_table = 'ir_autovacuum'
        verbose_name = 'Barrido automático'
        verbose_name_plural = 'Barridos automáticos'

    @staticmethod
    def _collect_methods():
        """
        Todos los ``(modelo, atributo, función)`` decorados con autovacuum.
        """
        return [
            (model, attr, func)
            for model in apps.get_models()
            for attr, func in inspect.getmembers(model, is_autovacuum)
        ]

    def _run_vacuum_cleaner(self):
        """≙ ``_run_vacuum_cleaner`` (``odoo19c: ir_autovacuum.py:27-61``):
        *"Perform a complete database cleanup by safely calling every
        ``@api.autovacuum`` decorated method."*

        Sólo corre como administrador y desde el cron: sin las dos cosas,
        ``AccessDenied`` (``:31-32``).
        """
        if not self.env.is_admin() or not self.env.context.get('cron_id'):
            raise AccessDenied()

        all_methods = self._collect_methods()
        # Barajar en cada corrida: evita que un método bloqueante deje
        # siempre sin correr a los que van detrás (comentario de la fuente).
        random.shuffle(all_methods)
        queue = collections.deque(all_methods)
        while queue:
            model, attr, func = queue.pop()
            _logger.debug('Llamando %s.%s()', model, attr)
            try:
                start_time = time.monotonic()
                result = _call_vacuum_method(model, func)
                # ≙ ``self.env['ir.cron']._commit_progress()`` (``:50``).
                # Va AQUI, entre la llamada y el reparto del resultado: un
                # metodo que revienta salta al ``except`` sin pasar por aqui,
                # y su trabajo a medias se descarta. Comitearlo antes de
                # llamar, o en un ``finally``, asentaria ese trabajo parcial.
                IrCron._commit_progress()
                if isinstance(result, tuple) and len(result) == 2:
                    func_done, func_remaining = result
                    _logger.debug(
                        '%s.%s  barrió %r registros, restantes %r',
                        model,
                        attr,
                        func_done,
                        func_remaining,
                    )
                    if func_remaining:
                        queue.appendleft((model, attr, func))
                _logger.debug(
                    '%s.%s  tomó %.2fs',
                    model,
                    attr,
                    time.monotonic() - start_time,
                )
            except Exception:
                # Un método roto no cancela el resto — se registra y se sigue.
                _logger.exception('Falló %s.%s()', model, attr)
                transaction.rollback()

    @autovacuum
    def _gc_orm_signaling(self):
        """Poda las tablas de señalización — ≙ ``:63-75``.

        Comentario de la fuente, verbatim: *"keep the last 10 entries for each
        signal, and all entries from the last hour. This keeps the signaling
        tables small enough for performance, but also gives a useful glimpse
        into the recent signaling history, including the timestamps of the
        increments"*.

        La lista de tablas sale de ``signaling_table_names()``, que ya la
        declara una vez para el eje y la migración; la fuente reconstruye
        ``['registry', *_CACHES_BY_KEY]`` aquí. El ``self.env.cr.execute`` de
        la fuente es ``self.env.execute_query`` para una sentencia sin filas.
        """
        for table in signaling_table_names():
            self.env.execute_query(SQL(
                "DELETE FROM %s WHERE id < (SELECT max(id)-9 FROM %s) "
                "AND date < NOW() - interval '1 hours'",
                SQL.identifier(table),
                SQL.identifier(table),
            ))
