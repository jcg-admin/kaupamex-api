# `_update_dependencies` y `_update_exclusions` de `ir.module.module`

Sucesora de `designs/ir-module-terp-create.md`. TASK-API-0397.
Referencia medida en `odoo-tools@abe4040ec1`.

## Contrato medido en la referencia

`odoo19c: odoo/addons/base/models/ir_module.py`:

- `:829-840` `_update_dependencies(depends=None, auto_install_requirements=())`:
  1. Vuelca `ir.module.module.dependency`.
  2. Inserta por SQL las dependencias que faltan y borra las que sobran.
  3. Fija `auto_install_required = (name = any(%s))` con la lista de
     requisitos.
  4. Invalida `auto_install_required` en el modelo y `dependencies_id` en el
     registro.
- `:852-860` `_update_exclusions(excludes=None)`: la misma forma sobre
  `ir_module_module_exclusion`, y luego invalida `exclusion_ids`.

## Estado del puerto, medido

- `grep -n "_update_dependencies\|_update_exclusions"` sobre `src/addons/base`
  y `src/modules` da 0 definiciones. Ninguno de los dos existe.
- El único escritor de hoy es `update_module_list._sync_dependencies`. Es el
  consumidor que el porte de `update_list` sustituirá. Escribe con
  `IrModuleDependency.objects` y no toca exclusiones.
- Los campos que leen existen: `dependencies_id` y `exclusion_ids` (One2many,
  unidad `ir-module-dependency-module-id`), y
  `IrModuleDependency.auto_install_required`. Las tablas y columnas
  (`ir_module_module_dependency(module_id, name)`,
  `ir_module_module_exclusion(module_id, name)`) llevan los nombres de la
  fuente (`db_column='module_id'`).
- El SQL crudo de este archivo pasa por `self.env.execute_query(SQL(...))`
  (`ir_module.py:705,739`). `env.cr` es aquí la conexión de Django, no un
  cursor con `execute` (`orm/environments.py:1110-1115`).

## Lo que esta unidad hace

Porta las dos funciones con el cuerpo de la fuente. Cada `cr.execute(sql,
params)` pasa a ser `self.env.execute_query(SQL(sql, *params))`, con
`= any(%s)` y una lista, como ya hace el puerto.

## Unidades siguientes, con su precondición medida

- `_update_category` lee `category_id.parent_id` como registro. El campo del
  puerto se llama `parent` (`ir_module.py:92`), y `parent_id` es su attname
  entero. Precondición: renombrarlo a `parent_id`, con la misma forma que
  `ir-module-dependency-module-id`.
- `_update_countries` invalida `res.company.uninstalled_l10n_module_ids`, que
  no existe en el puerto (`res_company.py:78-80` lo declara ausente).
  `flush_model` indexa el registro de campos por nombre, así que un nombre
  desconocido no se puede invalidar. Precondición: portar ese campo calculado.
- `_update_from_terp` llama a las cuatro. Va después de las tres anteriores.

## Pruebas (RED)

`tests/unit/base/test_ir_module_update_links.py`:

- `_update_dependencies(['a', 'b'], ['a'])` deja exactamente `a` y `b`, con
  `auto_install_required` verdadero sólo en `a`.
- Una segunda llamada con `['b']` borra `a` y conserva `b`.
- `dependencies_id` relee el estado nuevo tras la llamada (invalidación).
- `_update_exclusions(['x'])`, y después `['y']`, deja sólo `y`, y
  `exclusion_ids` lo refleja.

## Medido

| Símbolo | Cambio |
|---|---|
| `IrModule._update_dependencies` | nuevo |
| `IrModule._update_exclusions` | nuevo |

## Diferencia de esquema, medida al ejecutar el RED

El primer verde intentado falló con `NotNullViolation: null value in column
"create_date" of relation "ir_module_module_dependency"`. En la fuente, las
columnas de auditoría admiten nulo, y su `INSERT` no las nombra. Aquí
`TimeStampedModel.create_date`/`write_date` son NOT NULL y no tienen default en
la base (`timestamped_mixin.py:126-131`). El puerto ya resolvió esta misma
forma en `IrModelData._build_insert_xmlids_values` (`ir_model.py:3397-3398`):
el `INSERT` crudo añade el par con `now() at time zone 'UTC'`. Los dos `INSERT`
de esta unidad hacen lo mismo. Que las columnas admitan nulo como en la fuente
es una decisión transversal sobre todas las tablas, fuera de esta unidad.

El segundo intento falló con `null value in column "auto_install_required"`.
Pasa lo mismo: en la fuente el `Boolean` admite nulo en la base, y el `UPDATE`
que sigue al `INSERT` lo fija. Aquí es NOT NULL. El `INSERT` lo nombra con el
`default=True` del campo (`odoo19c: ir_module.py:1016-1017`). El estado final
tras el `UPDATE` es el de la fuente.

## Anulaciones, medidas

Sobre `tests/unit/base/test_ir_module_update_links.py` (4 casos), con
`annul-links.py`. La restauración, comprobada con `cmp`, dio `True`.

| Retirado | Casos que caen |
|---|---|
| borrado de dependencias sobrantes | `test_update_dependencies_deletes_what_is_no_longer_needed` |
| `UPDATE` de `auto_install_required` | `test_update_dependencies_inserts_and_flags_requirements`, `test_update_dependencies_deletes_what_is_no_longer_needed` (los dos afirman la bandera) |
| borrado de exclusiones sobrantes | `test_update_exclusions_replaces_the_set` |
| `invalidate_recordset(['dependencies_id'])` | ninguno |
| `invalidate_recordset(['exclusion_ids'])` | ninguno |

Las dos invalidaciones que sobreviven no son controles ciegos: describen lo
que el puerto hace. La lectura de un x2many entre dos `BaseModel`
(`orm/models.py:6547`, `_x2many_descriptor_get`) consulta la base en cada
acceso. Lo midió una sonda: tras leer `dependencies_id`, se insertó una fila
por SQL **sin invalidar**, y la segunda lectura ya la devolvió
(`[] → ['zz']`). Las invalidaciones se portan con la fuente; en este árbol no
tienen efecto observable mientras el x2many no tenga caché.
