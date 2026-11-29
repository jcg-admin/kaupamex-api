# `button_install`, `button_upgrade`, `button_uninstall` de `ir.module.module`

Unidad `ir-module-button-family-0397` (TASK-API-0397). Sucesora registrada
en el settlement de `res-company-uninstalled-l10n-module-ids-0397`.
Referencia medida en `odoo-tools@abe4040ec1`.

## Contrato de la referencia

`odoo19c: odoo/addons/base/models/ir_module.py`:

| Símbolo | Líneas | Qué hace |
|---|---|---|
| `ACTION_DICT` | `:35-40` | acción `base.module.upgrade` que devuelven los tres botones |
| `check_external_dependencies(module_name, newstate)` | `:351-376` | `Manifest.check_manifest_dependencies()`; traduce `MissingDependency` a `UserError` con el estado pedido y la sugerencia `apt install` en Debian/Ubuntu |
| `_state_update(newstate, states_to_update, level=100)` | `:378-405` | recursión sobre `dependencies_id`; dependencia `unknown` → `UserError`; escribe `state` con `write` |
| `button_install` | `:407-474` | `_state_update('to install', ['uninstalled'])` en bucle con los `auto_install` cuyos requeridos están en estados de instalación y cuyo país coincide con alguna compañía; luego exclusiones individuales y de categoría `exclusive`; devuelve `ACTION_DICT` |
| `button_uninstall` | `:670-681` | rehúsa `server_wide_modules` y estados no instalados; `(self + downstream_dependencies()).write({'state': 'to remove'})` |
| `button_upgrade` | `:704-751` | `update_list()`; con `base`, añade todos los instalados; dependientes instalados por `ir.module.module.dependency`; `to upgrade`; instala las dependencias nuevas con `button_install` |

## Estado del puerto, medido

Los tres botones existen y delegan en `_request_module_change(operation)`
(`src/addons/base/models/ir_module.py:451-547`), una reimplementación con
`ModuleGraph`, `select_for_update` y `queryset.update`. Diverge de la
fuente en:

| Eje | Puerto | Fuente |
|---|---|---|
| retorno | lista ordenada de nombres | `ACTION_DICT` con su `name` |
| permiso | `is_system()` → `PermissionDenied` | `@assert_log_admin_access` → `AccessDenied` |
| errores | `ValidationError` | `UserError` con los mensajes de la fuente |
| escritura | `queryset.update` (sin `write`, sin invalidación) | `write` |
| `auto_install` | `ModuleGraph.auto_installable` sobre manifiestos | `auto_install_required` de las dependencias + `country_ids` contra compañías |
| exclusión de categoría `exclusive` | ausente | `:450-472` |
| `button_upgrade` | no llama a `update_list` ni instala dependencias nuevas | `:707,739-750` |
| dependencia externa | `_check_module_dependencies` estático (python/bin) | `check_external_dependencies` con mensajes por estado |

Ya portados y disponibles: `downstream_dependencies`, `upstream_dependencies`,
`button_reset_state`, `check_module_update`, `update_list`,
`get_module_info`, `country_ids`, `exclusion_ids`, `auto_install_required`,
`IrModuleCategory.exclusive`, `assert_log_admin_access`.

## Consumidores

- `addons/base_install_request/wizard/base_module_install_request.py:403`
  llama a `module.button_install()` y no usa el retorno.
- `tests/integration/base/test_module_state_requests.py`: nueve casos fijan
  la reimplementación (lista de nombres, `ValidationError`,
  `PermissionDenied`). Se ajustan al contrato de la fuente y se declara
  cada ajuste.
- `res_company.py:795` sólo lo menciona en un comentario.

## Lo que esta unidad hace

1. Porta `ACTION_DICT`, `check_external_dependencies`, `_state_update`,
   `button_install`, `button_uninstall` y `button_upgrade` tal cual la
   fuente.
2. Retira `_request_module_change` y `_check_module_dependencies`.
3. `config['skip_auto_install']` y `config['server_wide_modules']` se leen
   de `tools.config` del puerto; si alguno no existe, se mide y se declara
   antes de implementar.

## Medido antes de RED: un prerrequisito

- **`depend_id` y `state` de la dependencia no son campos.**
  `IrModuleDependency._compute_depend` y `_compute_state`
  (`src/addons/base/models/ir_module.py:1088-1123`) son métodos que
  devuelven el valor; la fuente los declara campos calculados
  (`odoo19c: odoo/addons/base/models/ir_module.py:1012-1014`, con
  `_compute_depend` en `:1021-1030` y `_search_depend` en `:1032-1037`).
  Lo mismo `exclusion_id` y `state` de la exclusión (`:1077-1079`,
  `:1084-1102`; puerto `:1225-1246`). Los tres botones de la fuente los
  leen como campos (`dep.depend_id.state`, `dep.state`,
  `module.dependencies_id.depend_id`, `exclusion.exclusion_id.shortdesc`).
  Su docstring justifica la divergencia por el N+1 de un calculado no
  almacenado resuelto por registro; la fuente lo resuelve por lote en su
  `compute`, y el ORM del puerto ya calcula por lote los calculados de
  `BaseModel`. **Unidad prerrequisito:**
  `ir-module-dependency-computed-fields-0397` — portar los cuatro como
  campos calculados de la fuente, con su búsqueda, y retirar los métodos
  (con sus consumidores medidos). Esta unidad depende de ella.
- **`tools.config` no expone `skip_auto_install` ni `server_wide_modules`.**
  `skip_auto_install` existe sólo como parámetro de
  `modules.db.initialize` (`src/modules/db.py:38`). Se mide en la unidad
  de los botones dónde vive cada opción antes de leerla.
