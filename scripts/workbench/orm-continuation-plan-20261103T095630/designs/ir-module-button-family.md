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

## Medido tras el prerrequisito (asentado en `cbc62bb3`)

**Corrección de la prosa de arriba.** «El ORM del puerto ya calcula por lote
los calculados de `BaseModel`» es falso: la rama de fallo de caché de
`FieldDescriptor.__get__` calcula sobre la fila pedida, con la divergencia
declarada y su sucesor en `designs/compute-over-prefetch-window.md` (gate
f2-00626917). Los botones leen `dep.depend_id`, `dep.state` y
`exclusion.exclusion_id` registro a registro, así que funcionan igual; sólo
cambia el número de consultas, no el resultado.

**Las dos opciones de configuración.** `src/tools/config.py` expone cada
opción de la fuente como una función sobre las settings de Django
(`test_enable`, `default_productivity_apps`…). Ninguna de las dos existe:

| Opción de la fuente | Declaración | Por defecto | Aquí |
|---|---|---|---|
| `skip_auto_install` | `odoo19c: odoo/tools/config.py:237` (`--skip-auto-install`) | `False` | `skip_auto_install()` sobre `settings.SKIP_AUTO_INSTALL`, ausente = `False` |
| `server_wide_modules` | `:249` (`--load`), `DEFAULT_SERVER_WIDE_MODULES = ['base', 'rpc', 'web']` (`:30`), `base` y `web` forzados (`:663-668`) | `['base', 'rpc', 'web']` | `server_wide_modules()` sobre `settings.SERVER_WIDE_MODULES`, ausente = el default, con `base` y `web` antepuestos si faltan |

Se añaden las dos funciones en esta unidad, con su prueba, antes de los
botones que las leen.

## Medido al implementar

Cuatro piezas fuera de los botones, cada una destapada por un caso en rojo:

| Pieza | Fuente | Qué faltaba |
|---|---|---|
| `MissingDependency.__init__(msg_template, dependency)` | `odoo19c: odoo/modules/module.py:582-585` | la clase del puerto no guardaba `dependency`; `check_external_dependencies` la lee (`e.dependency`) |
| `_records_pointing_at` para un campo sin columna | `odoo19c: odoo/orm/models.py:6910` (`model.search([(field.name, 'in', ids)], order='id')`), bajo `sudo()` y `active_test=False` (`:6859`) | el puerto filtraba por SQL; escribir `state` de un módulo recorría `depend_id.state` y moría con *Cannot convert … depend_id to SQL* |
| `config.skip_auto_install()` y `config.server_wide_modules()` | `odoo19c: odoo/tools/config.py:30-31,237,249,663-668` | no existían |
| `_auto_install_apps(env)` de `base_install_request` | `odoo19c: base_install_request/__init__.py:9-21` | llamaba al botón por fila sobre instancias de Django sin usuario; ahora es el cuerpo de la fuente sobre el recordset |

**Divergencia declarada en `button_install`:** `res.company` es un modelo de
Django, así que `self.env['res.company'].search([]).country_id` recorre las
compañías de `env.db_alias` y lee `country_id` por el campo calculado; no
aplica reglas de compañía (el botón exige administrador).

**Sucesor registrado:** el cuerpo de `check_python_external_dependency`
(`odoo19c: odoo/modules/module.py:588-612`: `Requirement`, marcadores,
`importlib.metadata.version`, desajuste de versión) sigue la forma propia
del puerto (`find_spec` con un mapa de nombres); esta unidad sólo le hace
pasar la dependencia a `MissingDependency`. Unidad
`check-python-external-dependency-0397`.

## Anulaciones medidas

Subconjunto: `test_module_state_requests.py`, `test_config_module_options.py`,
`test_ir_module_dependencies.py` (46 casos), `PYTHONDONTWRITEBYTECODE=1`,
restaurado y comprobado con `cmp`:

| Anulación | Resultado |
|---|---|
| `skip_auto_install` ignorado | 1 failed (`test_skip_auto_install_leaves_the_bridge`) |
| sin el filtro de país del `auto_install` | 1 failed (`test_a_country_bridge_needs_a_company_in_its_country`) |
| sin la comprobación de categoría exclusiva | 1 failed (`test_an_exclusive_category_admits_one_dependency_chain`) |
| `_records_pointing_at` siempre por SQL | 7 failed: los casos que escriben `state` con dependientes que recorrer |
| `MissingDependency` sin `dependency` | 1 failed (`test_a_missing_external_dependency_names_the_state`) |

## Símbolos

| Símbolo | Archivo | Fuente |
|---|---|---|
| `ACTION_DICT` | `src/addons/base/models/ir_module.py` | `odoo19c: odoo/addons/base/models/ir_module.py:35-40` |
| `IrModule.check_external_dependencies` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:351-376` |
| `IrModule._state_update` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:378-405` |
| `IrModule.button_install` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:407-474` |
| `IrModule.button_install.must_install` (anidada) | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:418-422` |
| `IrModule.button_install.closure` (anidada) | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:451-456` |
| `IrModule.button_uninstall` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:668-681` |
| `IrModule.button_upgrade` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:703-751` |

Prueba: `tests/integration/base/test_module_state_requests.py`;
configuración, `tests/unit/tools/test_config_module_options.py`.
