# El comando `update_module_list` delega en `IrModule.update_list`

Sucesora de `designs/ir-module-update-list.md` (unidad
`update-module-list-delegates-0397`, TASK-API-0397). Referencia medida en
`odoo-tools@abe4040ec1`.

## Contrato de la referencia

`odoo19c: odoo/addons/base/models/ir_module.py:785-821`: el recorrido del
catálogo es `update_list`, y nada más lo reimplementa. En la fuente lo
invocan la carga de módulos y el botón de la vista; no existe un segundo
recorrido con lectores de manifiesto propios.

## Estado del puerto, medido

`src/addons/base/management/commands/update_module_list.py` reimplementa
el recorrido con `read_manifest` y `values_from_manifest`
(`addons/authz/declaration.py`) y `Command._sync_dependencies`. Son tres
piezas que duplican `Manifest.all_addon_manifests`, `get_values_from_terp`
y `_update_dependencies`, ya portadas. Divergencias medidas de esa
reimplementación frente a la fuente:

| Comportamiento | Comando | Fuente |
|---|---|---|
| qué cuenta como «actualizado» | cualquier valor cambiado | versión del manifiesto mayor que `latest_version` (`:808`) |
| `maintainer`/`contributors` ausentes | `''` | `False` (`:752-768`) |
| países y exclusiones | no se sincronizan | `_update_from_terp` (`:823-827`) |

Lo que el comando tiene y la fuente no, y que se conserva porque es
superficie de operación del Consumer, no recorrido:

- `--database` y la transacción sobre ese alias;
- `--dry-run`;
- el informe con denominador (`h-api-649`) y el de `auto_install`;
- `validate_category_paths` antes de escribir;
- dos columnas que la fuente no almacena y que sirve el contrato HTTP de
  `controllers/module_catalogue.py:24`: `version` (la del manifiesto, que
  en la fuente es el calculado `installed_version`, `:212-215`) y
  `category_path` (la ruta cruda del manifiesto).

## Cómo se vincula al alias — medido

`Environment(using, SUPERUSER_ID, {})` como gestor fija `_cr` al alias
(`orm/environments.py:1087-1089`); el router lee `get_current_cr()` antes
que la empresa (`orm/routers.py:205-207`), y `Environment.execute_query`
usa `db_alias` (`:1640-1646`). La carga de módulos ya opera así
(`modules/loading.py:261`). Bajo ese entorno, `create`, `search`,
`execute_query` y la invalidación de `update_list` caen en el alias.

## Lo que esta unidad hace

1. `Command._refresh` abre `Environment(using, SUPERUSER_ID, {})` dentro de
   `transaction.atomic(using=using)`, bloquea las filas como hoy, valida
   las rutas de categoría y llama a `env['ir.module.module'].update_list()`;
   el informe publica `[actualizados, añadidos]` de su retorno.
2. Después escribe `version` y `category_path` (las dos columnas propias
   del contrato HTTP) desde el manifiesto, por nombre, en ese alias.
   `version` pasa a ser `Manifest.version`, la versión adaptada a la serie
   (`adapt_version`), que es el valor que la fuente expone como
   `installed_version` (`:212-215`). El comando escribía la cadena cruda
   del manifiesto; las pruebas que fijan la cruda (`'2.0'`) pasan a
   `adapt_version('2.0')`, y el cambio se declara en el commit.
3. `--dry-run` ejecuta lo mismo y revierte con
   `transaction.set_rollback(True, using=using)`: los conteos son los
   reales y no queda escritura.
4. Se retiran `Command._sync_dependencies` y el uso de `read_manifest` y
   `values_from_manifest` en el comando. `values_from_manifest` sigue
   vivo para `tests/integration/base/test_ir_module_manifest.py`; su
   destino es decisión aparte (no tiene otro consumidor de producción).

## Pruebas

Las pruebas del comando que fijan la reimplementación se ajustan al
contrato de la fuente, y se declara cada ajuste:

- el fixture `manifests` de
  `tests/integration/base/test_module_catalog_database.py` sustituía
  `read_manifest`, `get_modules` y `get_module_path` del comando; pasa a
  escribir los manifiestos en una raíz temporal con
  `modules.module.ADDONS_PATHS` y limpiar la caché de
  `Manifest._get_manifest_from_addons`, como
  `tests/unit/base/test_ir_module_update_list.py`;
- `test_catalog_refresh_is_atomic_on_dependency_failure` parcheaba
  `Command._sync_dependencies`; pasa a parchear
  `IrModule._update_dependencies`, que es donde vive la escritura de
  dependencias en la fuente;
- se añade una prueba con un segundo alias registrado que comprueba que la
  delegación escribe en él y no en `default`.

## Medido

| Símbolo | Archivo | Fuente |
|---|---|---|
| `Command._refresh` | `src/addons/base/management/commands/update_module_list.py` | `odoo19c: odoo/addons/base/models/ir_module.py:785-821` |
| `Command._sync_dependencies` (retirado) | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:829-840` |

Pruebas: `tests/integration/base/test_module_catalog_database.py`,
`tests/unit/base/test_update_module_list_roots.py`,
`tests/unit/base/test_update_module_list_auto_install.py`.

## Lo que la implementación midió

- **Cinco manifiestos declaraban `'license': 'propio'`**
  (`addons/authz`, `authz_audit`, `base_bank`, `helpdesk`,
  `sale_subscription`). No es un valor de `IrModule.LICENSES`
  (`ir_module.py:311-326`): la licencia de un addon propio es
  `'Confidential'` (`addons/authz/declaration.py: OWN_LICENSE`). El comando
  viejo lo guardaba con `save()` sin pasar por la validación de la
  selección; `update_list` escribe con `write`, que valida
  (`fields_selection.py:238`), y revienta. Se corrigen los cinco
  manifiestos a `'Confidential'`; no es re-etiquetar una fuente
  (DEC-KX-03): los cinco declaran en su comentario que no heredan licencia.
- **Un segundo fixture fijaba la reimplementación:**
  `tests/integration/base/test_modules_db_initialize.py` sustituía
  `get_modules`, `get_module_path` y `read_manifest` del comando. Pasa a
  escribir los manifiestos en disco, como el primero.
- **La fuente no lleva `uninstalled` → `uninstallable`.** Sólo devuelve a
  `uninstalled` el que vuelve a ser instalable (`:805-806`). El caso
  `('uninstalled', False, 'uninstallable')` de
  `test_availability_refresh_only_changes_non_operational_states` fijaba la
  reimplementación; su esperado pasa a `'uninstalled'`.

## Anulaciones (medidas 2026-11-29, restauración verificada con `cmp`)

| Anulación | Cae |
|---|---|
| sin `set_rollback` en `--dry-run` | `test_dry_run_preserves_both_version_sources`, `test_dry_run_does_not_change_states_or_dependencies`, `test_category_dry_run_never_creates_a_tree` |
| sin `_sync_catalogue_columns` | `test_refresh_preserves_installed_version_when_manifest_changes`, `test_new_catalog_entry_has_unknown_installed_version`, `test_refresh_populates_category_relation_and_preserves_manifest_path` |
| sin `validate_category_paths` | `test_category_identity_collision_rolls_back_catalogue_updates` |
