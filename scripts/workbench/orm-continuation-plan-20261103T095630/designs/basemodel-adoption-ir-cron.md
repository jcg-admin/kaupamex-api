# Adopción de BaseModel en `ir.cron`: forma de escritura y de recordset

Unidad `basemodel-adoption-ir-cron-0397` (TASK-API-0397). Fuente:
`odoo19c: odoo/addons/base/models/ir_cron.py:91-933` (`odoo-tools@abe4040ec1`).
Puerto: `src/addons/base/models/ir_cron.py`. Escrito 2026-11-30T15:59:11,
antes de tocar código.

## Contrato de la fuente (los símbolos de esta unidad)

| Símbolo | Fuente | Contrato |
|---|---|---|
| clase | `:91` | `models.Model` de la fuente, o sea `BaseModel` aquí |
| `cron_name` | `:109` | `Char` calculado **almacenado**; `_order = 'cron_name, id'` ordena por esa columna |
| `_compute_cron_name` | `:129-132` | `@api.depends('ir_actions_server_id.name')`, lee el nombre con `lang='en_US'` |
| `interval_number`, `priority` | `:113`, `:120` | `aggregator='avg'` y `aggregator=None` |
| `create` | `:134-140` | `@api.model_create_multi`; `vals['usage'] = 'ir_cron'`; con `ODOO_NOTIFY_CRON_CHANGES`, `postcommit.add(self._notifydb)` |
| `default_get` | `:142-148` | `default_state='code'` en el contexto si no viene; parámetro `fields` |
| `_update_failure_count` | `:570-622` | `@api.model (self, job, status)`; `UPDATE` directo, sin pasar por `write` |
| `_clear_schedule` | `:624-632` | `@api.model (self, job)`; `DELETE` de los disparos vencidos |
| `_reschedule_later` | `:634-657` | `@api.model (self, job)`; `UPDATE` directo de `nextcall` y `lastcall` |
| `_reschedule_asap` | `:659-669` | `@api.model (self, job)`; `INSERT` directo de un disparo |
| `write` | `:697-708` | `lock_for_update(allow_referencing=True)`, `LockError` → `UserError`; con `'nextcall' in vals or vals.get('active')` y la variable, `postcommit.add(self._notifydb)` |
| `_unlink_unless_running` | `:710-719` | `@api.ondelete(at_uninstall=False)`; `lock_for_update()`, `LockError` → `UserError` |
| `toggle` | `:721-733` | `@api.model (self, model, domain)`; dominio de la fuente con `search_count`; `lock_for_update` y `write({'active': …})` |
| `_notify_progress` | `:823-843` | `@api.deprecated("Since 19.0, use _commit_progress")` |
| `IrCronTrigger._gc_cron_triggers` | `:906-915` | `@api.autovacuum (self)`; `search(dominio, limit=GC_UNLINK_LIMIT).unlink()` |
| `IrCronProgress._gc_cron_progress` | `:929-933` | `@api.autovacuum (self)`; ídem sobre `create_date` |

## Medido en el puerto

- `IrCron(DefaultGetMixin, RecordLoaderMixin, CheckCompanyMixin, Model)`, sin
  `BaseModel`. `IrCronTrigger` e `IrCronProgress` ya lo son.
- `cron_name` es una `property` y el orden lo da
  `Meta.ordering = ['ir_actions_server__name', 'id']`: no hay columna.
- No existen `create`, `write` ni `@api.ondelete`. Sus cometidos los cumplen
  `save()` (uso `ir_cron`, candado `nowait`, aviso por `on_commit`) y
  `delete()`.
- `default_get(cls, fields_wanted=None)`: el parámetro no lleva el nombre de la
  fuente.
- Los cuatro métodos de reprogramación aceptan `job=None` y caen a `self`; la
  fuente exige `job`. Las dos llamadas de `test_ir_cron_timezone.py` lo
  omiten.
- `toggle(self, model, domain)` toma el dominio como argumentos de Django
  (`objects.filter(**domain)`). Ningún llamador en producción.
- **`_gc_cron_triggers` y `_gc_cron_progress` no llevan `@api.autovacuum`.**
  `ir.autovacuum` sólo llama a lo marcado con `_autovacuum`
  (`ir_autovacuum.py:114-116`, `orm/decorators.py:304`), así que **el barrido
  de los dos nunca corre desde el cron**: hoy sólo lo ejecutan los tests,
  llamándolo sobre la clase.
- `_notify_progress` sin `@api.deprecated`.
- `interval_number` y `priority` sin `aggregator`.
- ACL igual a la fuente (`ir_model_access.py:100-112`).

## Diseño

1. `class IrCron(models.BaseModel)`. Los tres mixins ya entran por
   `BaseModel`; declararlos otra vez sólo desordena el MRO.
2. `cron_name` pasa a `fields.Char(compute='_compute_cron_name', store=True)`
   con `_compute_cron_name` de la fuente: `@api.depends('ir_actions_server.name')`
   y la lectura con `lang='en_US'`. `Meta.ordering = ['cron_name', 'id']`. La
   migración añade la columna y la calcula sobre las filas existentes con
   `ComputeStoredFields` (precedente: `0153`), en la migración
   `0168_ir_cron_cron_name`. Se retira la `property`.
3. `create` como `@api.model_create_multi` de clase, con el precedente de
   `ResLang`: fija `usage = 'ir_cron'` en cada `vals` (va a la acción delegada
   por `_inherits`) y registra el aviso.
4. `write` con el cuerpo de la fuente: `lock_for_update(allow_referencing=True)`,
   `LockError` → `UserError` con su mensaje, aviso con la condición de la
   fuente y `super().write`.
5. `_unlink_unless_running` con `@api.ondelete(at_uninstall=False)` y
   `lock_for_update()`.
6. `save()` se queda como la puerta de Django (`objects.create`, la siembra
   con `get_or_create`, `save` en las pruebas), que no pasa por
   `create`/`write`. `BaseModel.write` termina en `save()`
   (`orm/models.py:2970`); volver a tomar el candado en la misma transacción no
   cambia nada. **`delete()` se retira**: el colector de Django ya corre las
   `@api.ondelete` antes de reunir cualquier borrado, el de un `QuerySet`
   incluido (`orm.models._run_ondelete_on_delete`), así que con el decorador
   el guard llega también al `IrCron.objects.filter(...).delete()` de
   `ir_model.py:707`. Medido al implementar, después de escribir este
   diseño.
7. **El aviso no se duplica.** La fuente usa `cr.postcommit.add`, que es un
   conjunto: la misma función una vez por transacción. Aquí `create`/`write` y
   `save()` lo piden por un único helper `_notify_after_commit(using)` que
   registra `transaction.on_commit` una sola vez por transacción: la
   función interna `notify` lleva una marca, y el helper no da de alta una
   segunda si la lista de Django ya tiene una. Un `rollback` vacía la lista.
8. `default_get(cls, fields)`: sólo el nombre del parámetro; sigue siendo el
   `classmethod` de `DefaultGetMixin` que todo el árbol usa.
9. Los cuatro métodos de reprogramación pasan a `@api.model (self, job)`: `job`
   obligatorio, como en la fuente. Siguen escribiendo con
   `objects.filter(pk=…).update(...)` y `bulk_create`, que son el `UPDATE`/
   `INSERT` directo de la fuente: el runner tiene la fila bloqueada con
   `FOR NO KEY UPDATE` y pasar por `write` la volvería a pedir.
10. `toggle` como `@api.model (self, model, domain)` con el cuerpo de la fuente:
    `self.env[model].search_count(domain)` y `lock_for_update` →
    `write({'active': active})`.
11. `_notify_progress` con `@api.deprecated("Since 19.0, use _commit_progress")`.
12. `interval_number` con `aggregator='avg'`, `priority` con `aggregator=None`.
13. `_gc_cron_triggers` y `_gc_cron_progress` pasan a `@api.autovacuum (self)`
    con `self.search(dominio, limit=GC_UNLINK_LIMIT).unlink()`. Con eso el
    cron de autovacuum los encuentra.

## Fuera de esta unidad, con sucesor

- **El contrato de cursor del runner**: `_process_jobs(db_name)`,
  `_process_jobs_loop(cron_cr, *, job_ids)`, `_check_version(cron_cr)`,
  `_check_modules_state(cr, jobs)`, `_get_ready_sql_condition(cr)`,
  `_get_all_ready_jobs(cr)`, `_acquire_one_job(cr, job_id, *,
  include_not_ready)`, `_process_job(cron_cr, job)`, `_run_job(job)` con el
  job como `dict`, `_callback(self, cron_name, server_action_id)` y el cursor
  propio de `method_direct_trigger`. Hoy son `classmethod` con `using=` y el job
  es una instancia. Cambiar los cursores es su propia unidad. Sucesor:
  `ir-cron-runner-cursor-contract-0397`.
- `_check_strictly_positive_interval` como `models.Constraint` de clase: hoy está
  en `Meta.constraints` con otro nombre. Lo resuelve el contrato de objetos de
  tabla (`table-objects-meta-0397`, tarea #58).

## Pruebas

Nuevo `tests/unit/base/test_ir_cron_basemodel.py`:

- `cron_name` se guarda y sigue al nombre de la acción al escribirlo;
  `search([])` ordena por él.
- `create` fija `usage = 'ir_cron'` en la acción delegada.
- `write` sobre un cron bloqueado por otra conexión da `UserError`; `unlink`
  también.
- `default_get(['state'])` da `code`; con `default_state` en el contexto, ese.
- `toggle` con un dominio que encuentra registros activa; con uno vacío,
  desactiva.
- `_gc_cron_triggers` y `_gc_cron_progress` están entre los métodos que
  `ir.autovacuum` recoge (`is_autovacuum`).
- El aviso se registra una sola vez por transacción con
  `NOTIFY_CRON_CHANGES` activa.

Controles de anulación:

- retirar `@api.autovacuum` del barrido de disparos hace caer exactamente su
  aserción de recogida;
- volver a la `property` de `cron_name` hace caer exactamente las aserciones de
  columna y orden.

Subconjunto derivado: los archivos de la sección «Tests» de
`research-ir-cron.md` más este.
