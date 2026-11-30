# Adopción de `BaseModel` en `ir.autovacuum`

Unidad hija del paraguas `basemodel-adoption-0397` (TASK-API-0397). Fuente:
`odoo19c: odoo/addons/base/models/ir_autovacuum.py` (odoo-tools@abe4040ec1).

## Lo que el puerto tiene hoy, medido

- `IrAutovacuum(RecordLoaderMixin, django_models.Model)` con
  `Meta.managed = False`. La fuente es un `AbstractModel` (`:22`): un modelo
  registrado por nombre y sin tabla.
- `_run_vacuum_cleaner` y `_gc_orm_signaling` son `classmethod`. Su
  docstring lo justifica así: «el runner del cron invoca
  `getattr(apps.get_model(m), método)()`». Esa premisa caducó: desde
  `cron-runs-server-action-0397` el cron ejecuta el `code` de su acción
  (`ir_cron.py:_callback` → `ir_actions_server.run()`), y el código
  `model._run_vacuum_cleaner()` recibe `model = env['ir.autovacuum']`, que
  para un `BaseModel` es el recordset vacío.
- El guard levanta `PermissionError` y sólo mira `cron_id`. La fuente
  levanta `AccessDenied` cuando falta `cron_id` **o** el entorno no es
  administrador (`:31-32`: `not self.env.is_admin()`).
- `_gc_orm_signaling` borra con un cursor de `django.db.connection`. La
  fuente usa `self.env.cr` (`:73`).

## Qué cambia

1. La clase pasa a `models.BaseModel`. Conserva `Meta.managed = False` y
   `db_table`, el mapeo ya declarado de `_auto = False`, y no gana tabla.
   No usa `TimeStampedModel`: sin tabla no hay columnas de auditoría.
2. `_run_vacuum_cleaner(self)` es de instancia y su guard es el de la
   fuente: `AccessDenied` si `not self.env.is_admin()` o falta `cron_id`.
   El recorrido sigue en `_collect_methods`, que reparte por
   `_call_vacuum_method`; ninguno de los dos cambia de contrato.
3. `_gc_orm_signaling(self)` es de instancia, con `@api.autovacuum`, y
   borra por `self.env.execute_query(SQL(...))`, el equivalente del
   `self.env.cr.execute` de la fuente para una sentencia sin filas.
4. Consumidores: las pruebas que llaman a los dos métodos sobre la clase
   pasan a `env()['ir.autovacuum']`.

## Símbolos

| Símbolo | Archivo | Fuente | Prueba |
|---|---|---|---|
| `IrAutovacuum` | `src/addons/base/models/ir_autovacuum.py` | `odoo19c: odoo/addons/base/models/ir_autovacuum.py:22-25` | `tests/unit/base/test_ir_autovacuum_basemodel.py` |
| `IrAutovacuum._run_vacuum_cleaner` | ídem | `odoo19c: odoo/addons/base/models/ir_autovacuum.py:27-61` | `tests/integration/base/test_ir_autovacuum_commits_progress.py` |
| `IrAutovacuum._gc_orm_signaling` | ídem | `odoo19c: odoo/addons/base/models/ir_autovacuum.py:63-75` | `tests/unit/base/test_ir_autovacuum_gc_signaling.py` |
