# `update_list`, `_update_from_terp` y `_update_countries` de `ir.module.module`

Sucesora de `designs/res-company-uninstalled-l10n-module-ids.md`. Cierra la
cadena que abrió `designs/res-company-l10n-module-ids-precondition.md`.
TASK-API-0397. Referencia medida en `odoo-tools@abe4040ec1`.

## Contrato medido en la referencia

`odoo19c: odoo/addons/base/models/ir_module.py`:

- `:785-821` `@assert_log_admin_access` + `@api.model update_list()`:
  devuelve `[actualizados,
  añadidos]`. Recorre `modules.Manifest.all_addon_manifests()`; para un
  módulo conocido escribe sólo los valores de `get_values_from_terp` que
  cambiaron, pasa `uninstallable` → `uninstalled` si vuelve a ser
  instalable, y cuenta como actualizado el que trae versión mayor que
  `latest_version`; uno nuevo se crea `uninstalled` o `uninstallable`.
  Cada uno termina en `_update_from_terp(terp)`.
- `:823-827` `_update_from_terp(terp)`: dependencias (con
  `auto_install`), países, exclusiones y categoría, en ese orden.
- `:842-850` `_update_countries(countries=())`: sincroniza `module_country`
  con los códigos en mayúsculas, invalida `country_ids` y
  `res.company.uninstalled_l10n_module_ids`.

## Estado del puerto, medido

- Ya portados y asentados: `get_module_info`, `get_values_from_terp`,
  `_update_dependencies`, `_update_exclusions`, `_update_category`,
  `Manifest.all_addon_manifests` y `ResCompany.uninstalled_l10n_module_ids`.
- No existen `update_list`, `_update_from_terp` ni `_update_countries`.
- Su papel lo cumple hoy el comando `update_module_list`
  (`src/addons/base/management/commands/update_module_list.py`), que
  reimplementa el recorrido con piezas propias (`read_manifest`,
  `values_from_manifest`, `_sync_dependencies`) y añade superficie que la
  fuente no tiene en el modelo: `--database`, `--dry-run` y dos informes.
  Lo prueban cinco archivos de `tests/`.

## Lo que esta unidad hace

1. Porta `_update_countries`, `_update_from_terp` y `update_list` en
   `IrModule`, tal cual la fuente.
2. `maintainer`, `contributors` e `icon` pasan a admitir NULL (migración
   `0161`): la fuente los declara `fields.Char` sin `required`
   (`odoo19c: odoo/addons/base/models/ir_module.py:752-768`) y
   `get_values_from_terp` escribe `False` cuando el manifiesto no los trae.
   Con `NOT NULL`, `update_list` revienta sobre el primer manifiesto sin
   `contributors`. El `default=''` se conserva.
3. `invalidate_model` se llama con la clase del modelo Django
   (`invalidate_model(self.env['res.company'], [...])`): sobre un
   `QuerySet` el atributo `_fields` es el de Django (`None`).
4. **La delegación del comando queda como unidad sucesora, no en ésta.**
   El comando opera sobre un alias explícito (`--database`) dentro de
   `transaction.atomic(using=...)`, y `update_list` corre sobre `self.env`.
   Delegar exige medir antes que el `env` del modelo se vincula a ese
   alias (`create`, `search`, `execute_query` y la invalidación); sin esa
   medición la delegación podría escribir en la base por defecto mientras
   el comando cree escribir en otra. Sucesora:
   `update-module-list-delegates-0397` (mismo TASK-API-0397), primera
   unidad tras asentar ésta.

## Pruebas (RED)

`tests/unit/base/test_ir_module_update_list.py`:

- `_update_countries(['zq'])` liga el país en mayúsculas y retira el que
  sobra; invalida `uninstalled_l10n_module_ids` de la compañía.
- `_update_from_terp` llama a los cuatro en orden y con los valores del
  manifiesto.
- `update_list()` crea un módulo nuevo como `uninstalled`, devuelve
  `[0, 1]`, y en una segunda pasada `[0, 0]`; un módulo `uninstallable` que
  vuelve a ser instalable pasa a `uninstalled`.

## Medido

| Símbolo | Archivo | Fuente |
|---|---|---|
| `IrModule.update_list` | `src/addons/base/models/ir_module.py` | `odoo19c: odoo/addons/base/models/ir_module.py:785-821` |
| `IrModule._update_from_terp` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:823-827` |
| `IrModule._update_countries` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:842-850` |

| migración `0161_ir_module_nullable_terp_columns` | `src/addons/base/migrations/` | `odoo19c: odoo/addons/base/models/ir_module.py:752-768` |

Prueba: `tests/unit/base/test_ir_module_update_list.py`.

## Serie de versiones

`latest_version` del puerto está en la serie `0.1`
(`adapt_version('1.0')` → `0.1.1.0`); la prueba de conteo compara contra
`adapt_version`, no contra la cadena cruda del manifiesto.

## Anulaciones (medidas 2026-11-29, restauración verificada con `cmp`)

| Anulación | Cae |
|---|---|
| sin `c.upper()` en `_update_countries` | `test_update_countries_links_upper_codes_and_drops_the_rest`, `test_update_list_creates_then_leaves_a_new_module` |
| sin el `DELETE` de países sobrantes | `test_update_countries_links_upper_codes_and_drops_the_rest` |
| sin `invalidate_model` de la compañía | `test_update_countries_invalidates_the_company_list` |
| sin `uninstallable` → `uninstalled` | `test_update_list_reinstates_an_installable_module` |
| sin el conteo de versión | `test_a_new_version_counts_as_updated` |
| sin `_update_from_terp` en el recorrido | `test_update_list_creates_then_leaves_a_new_module` |

Cada anulación tumba sólo las pruebas que dependen de ella.
