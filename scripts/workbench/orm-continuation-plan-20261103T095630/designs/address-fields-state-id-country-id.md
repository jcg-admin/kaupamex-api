# `state_id`/`country_id` en `res.partner`, `res.company` y `res.country.state`

Sucesora de `designs/res-company-l10n-module-ids-precondition.md`, cuyo
censo ampliado fija el alcance. TASK-API-0397. Referencia medida en
`odoo-tools@abe4040ec1`.

## Contrato medido en la referencia

`odoo19c: odoo/addons/base/models/`:

- `res_partner.py:267-268`: `state_id` (Many2one a `res.country.state`,
  `ondelete='restrict'`, dominio `[('country_id', '=?', country_id)]`) y
  `country_id` (Many2one a `res.country`, `ondelete='restrict'`); `:269`
  `country_code` es `related='country_id.code'`.
- `res_company.py:73-80`: `state_id` y `country_id` calculados por
  `_compute_address` con inversos; `:124` la lista de dirección es
  `['street', 'street2', 'city', 'zip', 'state_id', 'country_id']`, con los
  mismos nombres en los dos modelos; `:189-197` los dos onchange.
- `res_country.py:204` `ResCountryState.country_id`, obligatorio e
  indexado.

## Estado del puerto, medido

- `ResPartner.state`/`country` (`res_partner.py:511-521`): FK almacenadas
  con `on_delete=SET_NULL`, sin `db_column`; columnas `state_id`/`country_id`.
- `ResCompany.state`/`country` (`res_company.py:620-638`): calculados, sin
  columna. Dos tuplas de dirección: `_ADDRESS_FIELDS` (`:288-295`) y
  `ADDRESS_FIELD_NAMES` (`:586-593`).
- `ResCountryState.country` (`res_country.py:293-297`): FK `PROTECT`,
  columna `country_id`.
- `orm/fields.py:1317` fija `copy=False` para todo campo llamado `state`. En
  el partner eso convierte una FK almacenada en no copiable, cuando en la
  fuente `state_id` se copia. El renombre corrige esa divergencia.
- `scripts/fk_naming_baseline.txt:601,608,610` lista las tres FK.

## Lo que esta unidad hace

1. Renombra `ResCountryState.country` → `country_id`, `ResPartner.state`/
   `country` → `state_id`/`country_id` con `db_column` (forma C, precedente
   `crm_lead.py:543-554`), y `ResCompany.state`/`country` →
   `state_id`/`country_id`. Las dos FK almacenadas usan una migración sólo de
   estado: las columnas no cambian.
2. Lleva las tuplas de dirección a `['street', 'street2', 'city', 'zip',
   'state_id', 'country_id']`, los `related`, los `depends` y los onchange.
3. Pasa cada consumidor del censo a los nombres nuevos. Los usos que hoy
   leen `country_id`/`state_id` como entero pasan a `country_id_id`/
   `state_id_id` o comparan registros, según la fuente.
4. Retira de `fk_naming_baseline.txt` las tres entradas y la traducción de
   `addons/portal/controllers/serializers.py:30-31`, que sobra.
5. `ondelete='restrict'` del partner frente a `SET_NULL` aquí es otro eje y
   queda fuera: lo registra esta unidad como divergencia, con sucesor.

## Pruebas (RED)

`tests/unit/base/test_address_fields_state_id_country_id.py`:

- `ResPartner` declara `state_id` y `country_id` con columnas `state_id` y
  `country_id`; no declara `state` ni `country`.
- `ResCompany._get_company_address_field_names()` es la lista de la fuente.
- Escribir `country_id` en una compañía llega al partner, y el onchange de
  `state_id` fija el país del estado.
- `ResCountryState.country_id` es el país del estado.
- Copiar un partner conserva `state_id`, como en la fuente.

El subconjunto derivado es el de todos los archivos del censo.

## Medido al implementar

- La migración `0160_address_fields_state_id_country_id` es sólo de estado:
  renombra las tres FK, conserva sus columnas y lleva el `ordering` y la
  restricción `unique_state_country_code` del estado a `country_id`.
  `makemigrations --check` queda sin cambios.
- Los usos que comparaban enteros pasan al attname nuevo:
  `account_fiscal_position.py` (`partner.country_id_id`,
  `partner.state_id_id`) y `res_bank.py:230` (`self.state.country_id_id`),
  porque el país del banco sigue llamándose `country`, como en la fuente.
- `addons/portal`: el contrato HTTP conserva las claves `state`/`country`,
  ahora declaradas con `source='state_id'`/`source='country_id'`, y la
  vista lee `'country_id' in datos`. Cambiar las claves rompería el
  contrato con la UI, que no está en esta sesión. Sucesor: llevar el
  contrato del portal a `state_id`/`country_id` junto con la UI.
- `ondelete='restrict'` del partner sigue como `SET_NULL`: sucesor, la
  política de borrado de `ResPartner.state_id`/`country_id`.
- Prosa heredada que ya no era cierta, corregida en el mismo pase:
  `account_edi_ubl.py:219`, `account_edi_ubl_pint_eu.py:60`,
  `base_vat/models/res_country.py:39` y el docstring de
  `test_ubl_tax_category_grouping_key.py`.
- Subconjunto derivado: los 139 archivos de `tests/` que nombran los campos
  sobre estos modelos, más la prueba nueva: 2161 passed antes de los
  últimos ajustes de `hr` y `res_bank`, que pasan después (32 passed). Una
  simulación del guion de renombre sobre los 1309 archivos restantes no
  encontró usos.

## Anulaciones, medidas

Sobre `tests/unit/base/test_address_fields_state_id_country_id.py` (4
casos), con `annul-address.py`. La restauración, comprobada con `cmp`, dio
`True`.

| Retirado | Casos que caen |
|---|---|
| `copy=False` añadido a `ResPartner.state_id` | `test_partner_copy_keeps_the_state_as_the_source_does` |
| orden de `ADDRESS_FIELD_NAMES` (invertido) | `test_company_address_field_names_are_the_source_list` |
| `db_column='country_id'` de `ResCountryState.country_id` | los 4, por error de arranque: el control de sincronía entre modelos y migraciones rehúsa una columna distinta antes de llegar a los casos |

La tercera fila no es exacta, y se declara así: el caso de la columna no
puede caer solo, porque cambiar la columna rompe la sincronía con la
migración y la sesión entera rehúsa arrancar.

## Símbolos tocados, con su fuente

Cada uno cambia sólo el nombre del campo de dirección que lee o escribe.

| Símbolo | Archivo | Fuente |
|---|---|---|
| `ResPartner._address_fields` | `src/addons/base/models/res_partner.py` | `odoo19c: odoo/addons/base/models/res_partner.py:660-662` |
| `ResPartner._onchange_country_id`, `ResPartner._onchange_state` | ídem | `odoo19c: odoo/addons/base/models/res_partner.py:587-596` |
| `ResPartner._compute_company_registry_label` | ídem | `odoo19c: odoo/addons/base/models/res_partner.py:534-540` |
| `ResPartner._get_address_format`, `ResPartner._prepare_display_address` | ídem | `odoo19c: odoo/addons/base/models/res_partner.py:1174-1194` |
| `ResPartner._display_address_depends` | ídem | `odoo19c: odoo/addons/base/models/res_partner.py:1209-1213` |
| `ResPartner._get_country_name`, `ResPartner._get_all_addr` | ídem | `odoo19c: odoo/addons/base/models/res_partner.py:1242-1254` |
| `FormatVatLabelMixin.vat_label_for` | ídem | `odoo19c: odoo/addons/base/models/res_partner.py:52-57` |
| `ResCompany._inverse_state`, `ResCompany._inverse_country` | `src/addons/base/models/res_company.py` | `odoo19c: odoo/addons/base/models/res_company.py:160-166` |
| `ResCompany.onchange_state`, `ResCompany.onchange_country` | ídem | `odoo19c: odoo/addons/base/models/res_company.py:190-197` |
| `ResBank._onchange_state`, `ResBank._onchange_country_id` | `src/addons/base/models/res_bank.py` | `odoo19c: odoo/addons/base/models/res_bank.py:62-71` |
| migración `0160_address_fields_state_id_country_id` | `src/addons/base/migrations/0160_address_fields_state_id_country_id.py` | `odoo19c: odoo/addons/base/models/res_partner.py:267-268` |
| `AccountFiscalPosition._get_fpos_validation_functions` (con `in_country_group`) | `addons/account/models/account_fiscal_position.py` | `odoo19c: addons/account/models/partner.py:215-243` |
| `AccountTaxGroup._compute_country` | `addons/account/models/account_tax_group.py` | `odoo19c: addons/account/models/account_tax.py:66-68` |
| `ChartTemplate.try_loading` | `addons/account/models/chart_template.py` | `odoo19c: addons/account/models/chart_template.py:140-150` |
| `compute_account_tax_fiscal_country`, `partner_fiscal_country_codes` | `addons/account/models/res_company.py` | `odoo19c: addons/account/models/company.py:387-392` y `odoo19c: addons/account/models/partner.py:342-349` |
| `AccountEdiCommon._get_tax_category_code` | `addons/account_edi_ubl_cii/models/account_edi_common.py` | `odoo19c: addons/account_edi_ubl_cii/models/account_edi_common.py:379-420` |
| `AccountEdiUBL._ubl_default_tax_category_grouping_key`, `AccountEdiUBL._ubl_get_partner_address_node`, `AccountEdiUBL._ubl_add_party_tax_scheme_nodes_vat_gst` | `addons/account_edi_ubl_cii/models/account_edi_ubl.py` | `odoo19c: addons/account_edi_ubl_cii/models/account_edi_ubl.py:92-157` y `odoo19c: addons/account_edi_ubl_cii/models/account_edi_ubl.py:1378-1410` |
| `AccountEdiUBLPintEU._ubl_get_delivery_node_from_delivery_address` | `addons/account_edi_ubl_cii/models/account_edi_ubl_pint_eu.py` | `odoo19c: addons/account_edi_ubl_cii/models/account_edi_ubl.py:1656-1670` |
| `_get_qr_code_vals_list` | `addons/account_qr_code_emv/models/res_bank.py` | `odoo19c: addons/account_qr_code_emv/models/res_bank.py:60-70` |
| `PartnerGeolocation.geo_localize` | `addons/base_geolocalize/models/res_partner.py` | `odoo19c: addons/base_geolocalize/models/res_partner.py:33-50` |
| `_partner_write` y `ADDRESS_FIELDS_TRIGGERING_RESET` | `addons/base_geolocalize/models/res_partner.py` | `odoo19c: addons/base_geolocalize/models/res_partner.py:12-21` |
| `ResConfigSettings._compute_company_informations` | `addons/base_setup/models/res_config_settings.py` | `odoo19c: addons/base_setup/models/res_config_settings.py:117-135` |
| `_build_vat_error_message`, `_compute_perform_vies_validation`, `_get_vat_required_valid` | `addons/base_vat/models/res_partner.py` | `odoo19c: addons/base_vat/models/res_partner.py:186-200`, `:349-360` y `:952-960` |
| `_default_country` (dos) | `addons/hr/models/hr_departure_reason.py`, `addons/hr/models/hr_payroll_structure_type.py` | `odoo19c: addons/hr/models/hr_departure_reason.py:14` y `odoo19c: addons/hr/models/hr_payroll_structure_type.py:12-15` |
| `HrVersion._default_salary_structure_for_company`, `HrVersion.company_country` | `addons/hr/models/hr_version.py` | `odoo19c: addons/hr/models/hr_version.py:46-50` y `odoo19c: addons/hr/models/hr_version.py:182-183` |
| `BaseDocumentLayout.prepare_display_address` | `addons/web/models/base_document_layout.py` | `odoo19c: odoo/addons/base/models/res_partner.py:1177-1194` |
| `_build_vcard` | `addons/web/models/res_partner.py` | `odoo19c: addons/web/models/res_partner.py:45-60` |

Pruebas: `tests/unit/base/test_address_fields_state_id_country_id.py`, más
el subconjunto derivado (`tests/integration/base/test_res_partner_address.py`,
`tests/unit/account/test_account_fiscal_position_resolution.py`,
`tests/unit/account_edi_ubl_cii/test_ubl_tax_category_grouping_key.py` y el
resto de los 139 archivos).

## Un verde que escondía la regresión, medido en F2

El primer F2 sobre `a8b0067e` dio 15173 passed y **9** xfailed, uno más
que la base (8). El nuevo era
`test_the_django_policy_matches_the_source_ondelete[base.ResCountryState.country]`:
la matriz `outputs/fk_reference_ondelete.tsv` nombra el campo con el nombre
medido entonces (`country`), el caso no encontraba el campo, y como la
lista `CORRECTED` ya no contenía esa identidad el caso llevaba un `xfail`
estricto que la excepción satisfacía. La política `PROTECT` dejó de
verificarse sin que nada fallara.

Corrección, sin tocar la matriz (es evidencia medida):

- `CORRECTED` vuelve a la identidad de la matriz, y `RENAMED` traduce las
  tres filas renombradas a su campo actual (`country_id`, `state_id`,
  `country_id`), como ya hacía con `IrActionsTodo.action`;
- `test_every_row_of_the_matrix_names_an_existing_field` exige que cada fila
  parametrizada resuelva a un campo que existe, para que un renombre no
  vuelva a esconderse en un `xfail`.

Anulación: retirada la entrada de `RENAMED` del estado, caen exactamente
`test_the_django_policy_matches_the_source_ondelete[base.ResCountryState.country]`
y `test_every_row_of_the_matrix_names_an_existing_field` (2 failed, 94
passed). Restauración comprobada con `cmp`.

Sucesor: la matriz conserva filas de modelos que ya no existen (por
ejemplo `base_automation.BaseAutomationAction`); el control nuevo se acota
a las filas parametrizadas, y la limpieza de las demás queda pendiente.

Prueba: `tests/unit/orm/test_delete_policy_contract.py`.
