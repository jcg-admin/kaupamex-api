# `get_values_from_terp` y `create` de `ir.module.module`

Sucesora de `designs/ir-module-country-ids.md`. Precondición:
`designs/ir-model-data-basemodel.md`. TASK-API-0397.
Referencia medida en `odoo-tools@abe4040ec1`.

## Contrato medido en la referencia

`odoo19c: odoo/addons/base/models/ir_module.py`:

- `:752-768` `@staticmethod get_values_from_terp(terp)` es una función pura.
  Mapea el dict del manifest a catorce claves: `description` (con `dedent`),
  `shortdesc`, `author` (`'Unknown'` por defecto), `maintainer` (`False`),
  `contributors` (unidos con `', '` o `False`), `website`, `license`
  (`'LGPL-3'`), `sequence` (`100`), `application`, `auto_install`
  (`is not False`), `icon` (`False`), `summary`, `url` (o `live_test_url`) y
  `to_buy` (`False`).
- `:771-783` `@api.model_create_multi create(vals_list)`: llama a
  `super().create`, y crea en lote un `ir.model.data` por módulo con
  `name='module_<name>'`, `model='ir.module.module'`, `module='base'`,
  `res_id=module.id` y `noupdate=True`.

## Estado del puerto, medido

- `grep -n "get_values_from_terp\|def create" src/addons/base/models/ir_module.py`
  da 0. Ninguno de los dos existe.
- El único análogo es `addons/authz/declaration.py::values_from_manifest`,
  una función propia que el gate estático usa sin Django. Diverge de la
  fuente en cinco puntos:
  1. `author` cae a `''`.
  2. `maintainer` cae a `''`.
  3. Le falta `sequence`.
  4. Añade `category`, `version`, `installable` y `depends`.
  5. `icon` cae a `''`.

  Esta unidad no la toca: su sucesor es el porte de `update_list`, que es
  quien consume el mapeo.
- `modules/db.py::_ensure_module_identities` ya crea `base.module_<name>` por
  módulo, de forma idempotente (≙ `db.py:72-76`). El `create` del ORM y ese
  camino no chocan: el segundo salta los nombres presentes.
- Ningún llamador de hoy pasa por el `create` del ORM de `ir.module.module`
  (`grep` de `['ir.module.module'].create` → 0). `update_module_list` crea
  con `IrModule.objects.using(using).create`, el camino de Django.

## Lo que esta unidad hace

1. Porta `get_values_from_terp` verbatim como `staticmethod` de `IrModule`.
2. Porta `create` verbatim; requiere que `env['ir.model.data']` sea un
   recordset (unidad previa).

## Pruebas (RED)

`tests/unit/base/test_ir_module_terp_create.py`:

- `get_values_from_terp({})` devuelve las catorce claves con los defaults de
  la fuente.
- Un manifest completo se mapea clave a clave: `dedent`, `contributors`
  unidos, `url` desde `live_test_url` y `auto_install` sobre una lista.
- `env['ir.module.module'].create([...])` crea `base.module_<name>` con
  `noupdate=True` y `res_id` del módulo, una fila por módulo.

## Medido

| Símbolo | Cambio |
|---|---|
| `IrModule.get_values_from_terp` | nuevo, verbatim |
| `IrModule.create` | nuevo, verbatim |

## Anulaciones, medidas

Sobre `tests/unit/base/test_ir_module_terp_create.py` (5 casos), con
`annul-terp.py`; la restauración comprobada con `cmp` dio `True`.

| Retirado | Caso que cae |
|---|---|
| `dedent` | `test_full_manifest_maps_key_by_key` |
| `author` por defecto `'Unknown'` | `test_empty_manifest_maps_to_the_source_defaults` |
| respaldo `live_test_url` | `test_full_manifest_maps_key_by_key` |
| `staticmethod` | `test_get_values_from_terp_is_a_staticmethod` |
| alta de `ir.model.data` en `create` | `test_create_records_one_module_xmlid_per_module` |
