# `update_list`, `_update_from_terp` y `_update_countries` de `ir.module.module`

Sucesora de `designs/res-company-uninstalled-l10n-module-ids.md`. Cierra la
cadena que abrió `designs/res-company-l10n-module-ids-precondition.md`.
TASK-API-0397. Referencia medida en `odoo-tools@abe4040ec1`.

## Contrato medido en la referencia

`odoo19c: odoo/addons/base/models/ir_module.py`:

- `:786-821` `@api.model update_list()`: devuelve `[actualizados,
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
2. El comando deja de reimplementar el recorrido: con escritura delega en
   `IrModule.update_list()` y conserva lo que es suyo (alias de base,
   `--dry-run`, informes). El `--dry-run` sigue calculando sin escribir.
3. Las pruebas del comando se mantienen; si alguna fija la forma
   reimplementada en lugar del contrato, se ajusta al de la fuente y se
   declara.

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
| `IrModule.update_list` | `src/addons/base/models/ir_module.py` | `odoo19c: odoo/addons/base/models/ir_module.py:786-821` |
| `IrModule._update_from_terp` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:823-827` |
| `IrModule._update_countries` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:842-850` |

Prueba: `tests/unit/base/test_ir_module_update_list.py`.
