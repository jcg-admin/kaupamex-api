# `depend_id`/`state` y `exclusion_id`/`state` como campos calculados

Unidad `ir-module-dependency-computed-fields-0397` (TASK-API-0397),
prerrequisito de `designs/ir-module-button-family.md`. Referencia medida en
`odoo-tools@abe4040ec1`.

## Contrato de la referencia

`odoo19c: odoo/addons/base/models/ir_module.py`:

| Símbolo | Líneas |
|---|---|
| `ModuleDependency.depend_id` (`Many2one`, `compute='_compute_depend'`, `search='_search_depend'`) | `:1012-1013` |
| `ModuleDependency.state` (`Selection(DEP_STATES)`, `compute='_compute_state'`) | `:1014` |
| `ModuleDependency._compute_depend` (`@api.depends('name')`, un `search` por lote) | `:1021-1030` |
| `ModuleDependency._search_depend(operator, value)` (`in`/`any`, si no `NotImplemented`) | `:1032-1036` |
| `ModuleDependency._compute_state` (`@api.depends('depend_id.state')`) | `:1038-1041` |
| `ModuleExclusion.exclusion_id`, `state` | `:1077-1079` |
| `ModuleExclusion._compute_exclusion`, `_search_exclusion`, `_compute_state` | `:1082-1102` |

## Estado del puerto, medido

`src/addons/base/models/ir_module.py:1088-1155` (dependencia) y
`:1225-1246` (exclusión): `_compute_depend`, `_compute_exclusion` y
`_compute_state` son métodos que **devuelven** el valor;
`_compute_depend_batch` resuelve por lote con `objects.filter`;
`_search_depend` recibe sólo `value`. No existen los campos `depend_id`,
`state` ni `exclusion_id`. La divergencia se justificaba por el N+1 de un
calculado resuelto por registro; los calculados de `BaseModel` del puerto
se calculan sobre el recordset, igual que en la fuente (precedente:
`IrActionsReport.model_id`, `ir_actions_report.py:470-477`, calculado y
buscable con `related_name='+'` y sin columna).

Consumidores medidos de los métodos: sólo
`tests/integration/base/test_ir_module_dependencies.py`.

## Lo que esta unidad hace

1. Declara `depend_id` y `state` en `IrModuleDependency`, y `exclusion_id`
   y `state` en `IrModuleExclusion`, como en la fuente: sin columna,
   `related_name='+'`.
2. Porta los cuerpos de `_compute_depend`, `_search_depend`,
   `_compute_state`, `_compute_exclusion` y `_search_exclusion` tal cual.
3. Retira `_compute_depend_batch` y la forma «devuelve el valor».
4. Ajusta `test_ir_module_dependencies.py` a leer los campos
   (`edge.depend_id`, `edge.state`) y declara el ajuste; conserva el caso de
   conteo de consultas sobre un lote.

## Pruebas (RED)

En `tests/integration/base/test_ir_module_dependencies.py`:

- `edge.depend_id` es el módulo con ese nombre; vacío si no está en el
  catálogo; `edge.state` es su estado o `unknown`.
- un lote de N aristas resuelve `depend_id` con una consulta;
- `search([('depend_id', 'in', ids)])` devuelve las aristas por nombre; un
  operador distinto de `in`/`any` no se traduce;
- lo mismo para `exclusion_id` y su `state`.

## Medido

| Símbolo | Archivo | Fuente |
|---|---|---|
| `IrModuleDependency.depend_id` | `src/addons/base/models/ir_module.py` | `odoo19c: odoo/addons/base/models/ir_module.py:1012-1013` |
| `IrModuleDependency.state` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:1014` |
| `IrModuleDependency._compute_depend` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:1021-1030` |
| `IrModuleDependency._search_depend` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:1032-1036` |
| `IrModuleDependency._compute_state` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:1038-1041` |
| `IrModuleExclusion.exclusion_id` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:1077-1078` |
| `IrModuleExclusion._compute_exclusion` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:1082-1090` |
| `IrModuleExclusion._search_exclusion` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:1092-1096` |
| `IrModuleExclusion._compute_state` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:1098-1102` |

Prueba: `tests/integration/base/test_ir_module_dependencies.py`.

## Medido al implementar: el cómputo no recibía su lote

Con los campos declarados, `edges.mapped('depend_id')` sobre dos aristas
emitió 6 consultas: por cada arista, la relectura de su fila, un `search`
de un solo nombre y la lectura del módulo. El cómputo corría **una vez por
registro**.

La causa no es de esta unidad. La fuente, en la rama de fallo de caché de
`Field.__get__`, calcula sobre la ventana de prelectura
(`odoo19c: odoo/orm/fields.py:1741`,
`recs = record if self.recursive else self._to_prefetch(record)`), con
caída al registro solo ante `AccessError`/`MissingError` (`:1742-1748`) y el
valor nulo para todo registro del lote que el cómputo no asignó
(`:1750-1757`). El puerto (`src/orm/fields.py`, rama `elif field.compute`)
llamaba `field.compute_value(instance)` sobre la fila sola, sin divergencia
declarada; `_to_prefetch` ya estaba portado (`fields.py:4944`) y nadie lo
usaba en esta rama.

La prueba de «una consulta» sobreespecificaba: la fuente tampoco hace una
sola, porque leer `name` de las aristas y de los módulos son lecturas de
columna, y en el puerto la lectura de columna va por fila (divergencia
declarada, sucesor #306). Lo que la fuente garantiza es que **el método de
cómputo corre una vez sobre el lote**; eso es lo que la prueba mide ahora,
contando invocaciones y el tamaño de `self` en cada una.

Cambio en el núcleo, dentro de esta unidad porque sin él el campo no tiene
la forma de la fuente: la rama `compute` de `__get__` calcula sobre
`_to_prefetch(instance)` (o la fila sola si el campo es `recursive`) cuando
`instance` es un recordset de `BaseModel` con id real, con la misma caída
y el mismo nulo para los no asignados. Es transversal: exige el gate
completo.

Anulación prevista: devolver la rama a `compute_value(instance)` → cae
exactamente el caso de lote (dos invocaciones de un registro); los demás
siguen en verde.

## Segunda causa, medida: `_to_prefetch` devolvía un `QuerySet`

Con la rama de `__get__` ya calculando sobre `_to_prefetch(instance)`, el
cómputo siguió recibiendo un registro por vez (`[1, 1]`). Sonda: la ventana
era correcta —`(a, b)`— pero `_field_to_prefetch` la devolvía como
`AccessQuerySet` (`browse(model_of(record), ids)`), y
`_invoke_compute_method` reparte un `QuerySet` fila por fila. La fuente
devuelve `record.browse(...)` (`odoo19c: odoo/orm/fields.py:1593`), un
recordset. Corregido: un recordset de `BaseModel` recibe `record.browse`;
una fila de Django sigue recibiendo el `QuerySet`. No hay otro consumidor
de `_to_prefetch` en el árbol (`tests/unit/orm/test_field_lifecycle_methods.py`
usa filas de Django y sigue en verde).

## Anulaciones medidas

Subconjunto: `test_ir_module_dependencies.py`,
`test_field_lifecycle_methods.py`, `test_ir_module_update_links.py`
(50 casos), con `PYTHONDONTWRITEBYTECODE=1`, restaurado y comprobado con
`cmp`:

| Anulación | Resultado |
|---|---|
| la rama `compute` de `__get__` usa la fila sola | 1 failed (`test_the_compute_runs_once_over_the_batch`), 49 passed |
| `_to_prefetch` devuelve el `QuerySet` también a un recordset | 1 failed (el mismo), 49 passed |

## Retirado de esta unidad tras el gate

El gate f2-00626917 falló en dos cuerpos de cómputo del puerto que no
iteran el lote. Activar la rama de `__get__` sobre la ventana es un cambio
transversal con su propio radio, así que sale de esta unidad a
`designs/compute-over-prefetch-window.md`, con la prueba de lote y sus dos
anulaciones. Aquí quedan los campos, sus cuerpos verbatim y `_to_prefetch`
devolviendo un recordset; la rama de `__get__` vuelve a la fila sola con la
divergencia declarada.
