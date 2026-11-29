# `uninstalled_l10n_module_ids` de `res.company`

Sucesora de `designs/address-fields-state-id-country-id.md`, que dejó a la
compañía con `country_id`. Habilita `_update_countries`, `_update_from_terp`
y `update_list` de `ir.module.module`. TASK-API-0397. Referencia medida en
`odoo-tools@abe4040ec1`.

## Contrato medido en la referencia

`odoo19c: odoo/addons/base/models/res_company.py`:

- `:95` `uninstalled_l10n_module_ids = fields.Many2many('ir.module.module',
  compute='_compute_uninstalled_l10n_module_ids')`, sin `store`.
- `:205-241` `@api.depends('country_id') _compute_uninstalled_l10n_module_ids`:
  vuelca `auto_install`, `country_ids` y `dependencies_id`; con una sola
  consulta agrupa por país los módulos con `auto_install`, no instalados, sin
  dependencia `auto_install_required` pendiente y con su país en
  `module_country`, para los países de `self.country_id.ids`; asigna a cada
  compañía los de su país.
- `:243-260` `install_l10n_modules` consume el campo y llama al instalador.

## Estado del puerto, medido

- `res_company.py:79-81` declara ausentes los dos símbolos, con el
  instalador como motivo.
- Existen todas las piezas que la consulta lee: `IrModule.auto_install`,
  `IrModule.country_ids` sobre `module_country` (`ir_module.py:380-381`),
  `IrModuleDependency.auto_install_required` y `ResCompany.country_id`
  (desde `a8b0067e`).
- Precedente de Many2many calculado sin tabla en un modelo de Django:
  `base_install_request.py:223-225` (`related_name='+'`), que asigna la
  lista de registros.

## Lo que esta unidad hace

1. Porta `uninstalled_l10n_module_ids` y
   `_compute_uninstalled_l10n_module_ids`, con la consulta de la fuente
   verbatim.
2. `install_l10n_modules` sigue fuera: llama a `button_install`, cuyo cuerpo
   aquí no es el de la fuente (instalador ausente, declarado en
   `ir_module.py`). Se registra como sucesor de esa familia.
3. Actualiza la declaración de `res_company.py:79-81`.

## Pruebas (RED)

`tests/unit/base/test_res_company_uninstalled_l10n_modules.py`:

- Un módulo con `auto_install`, no instalado y ligado al país de la
  compañía aparece en el campo.
- No aparece si está instalado, si su país es otro o si tiene una
  dependencia `auto_install_required` sin instalar.
- Una compañía sin país da el conjunto vacío.

## Medido

| Símbolo | Archivo | Fuente |
|---|---|---|
| `ResCompany.uninstalled_l10n_module_ids` | `src/addons/base/models/res_company.py` | `odoo19c: odoo/addons/base/models/res_company.py:95` |
| `ResCompany._compute_uninstalled_l10n_module_ids` | ídem | `odoo19c: odoo/addons/base/models/res_company.py:205-241` |

Prueba: `tests/unit/base/test_res_company_uninstalled_l10n_modules.py`.

## Medido al implementar

- La consulta es la de la fuente; el `state NOT IN %(install_states)s` con
  tupla pasa a `state <> ALL(%s)` con lista, porque psycopg 3 no adapta la
  tupla (precedente `orm/fields_relational.py:3551`). Se ejecuta con
  `orm.environments.execute_query`, tras volcar `ir.module.module` e
  `ir.module.module.dependency` como la fuente.
- Campo calculado sin tabla: `makemigrations --check` sin cambios.

## Anulaciones, medidas

Sobre `tests/unit/base/test_res_company_uninstalled_l10n_modules.py` (3
casos), con `annul-l10n.py`. La restauración, comprobada con `cmp`, dio
`True`.

| Retirado | Casos que caen |
|---|---|
| `module.auto_install` | `test_installed_or_foreign_or_blocked_modules_stay_out` |
| `state <> ALL(%s)` | `test_installed_or_foreign_or_blocked_modules_stay_out` |
| dependencia `auto_install_required` pendiente | `test_installed_or_foreign_or_blocked_modules_stay_out` |
| `country.id = ANY(%s)` | ninguno |

La cuarta fila no discrimina, y es por construcción: la consulta agrupa por
país y la compañía toma `mapping.get(self.country_id.id)`, así que el filtro
de países sólo reduce las filas que se leen; el resultado de cada compañía
no cambia. Ninguna prueba de resultado puede verlo.
