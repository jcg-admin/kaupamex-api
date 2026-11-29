# Precondición de `_update_countries`: los nombres de dirección de compañía y partner

Diagnóstico para la sucesora de `designs/ir-module-category-parent-id.md`.
TASK-API-0397. Referencia medida en `odoo-tools@abe4040ec1`.

## Cadena medida

1. `_update_countries` (`odoo19c: odoo/addons/base/models/ir_module.py:842-850`)
   termina con
   `self.env['res.company'].invalidate_model(['uninstalled_l10n_module_ids'])`.
2. `uninstalled_l10n_module_ids` no existe en el puerto
   (`res_company.py:78-80` lo declara ausente). En la fuente es un `Many2many`
   calculado (`odoo19c: odoo/addons/base/models/res_company.py:95`) con
   `@api.depends('country_id')` y el SQL de `:207-241`, que lee
   `module_country`, `ir_module_module_dependency.auto_install_required` y
   `self.country_id.ids`.
3. `ResCompany` llama `country` (y `state`) a lo que la fuente llama
   `country_id` (y `state_id`) (`res_company.py:620-638`).
4. Ese nombre no es sólo de la compañía. `_get_company_address_field_names`
   es, en la fuente, la lista `['street', 'street2', 'city', 'zip',
   'state_id', 'country_id']`, *«labeled same on both models»*
   (`odoo19c: res_company.py:121-124`). En el puerto, `ADDRESS_FIELD_NAMES`
   (`res_company.py:586-593`) se usa con `getattr(partner, fname)` y
   `setattr(self, fname, …)` en los dos sentidos, y `ResPartner` también
   declara `state` y `country` (`res_partner.py:511,517`). Renombrar sólo la
   compañía rompe el cómputo y los inversos de la dirección.

## Censo de consumidores (subagente de solo lectura, nivel 3)

El censo de `ResCompany.country`/`state` cuenta 67 líneas en 22 archivos (13
de producción y 9 de tests), más el attname `country_id` en otros 6 sitios.
`state` de compañía aparece en 6 de esas líneas. Lo verificado por mí:

- el riesgo de la tupla compartida (punto 4);
- la ausencia de migración: los dos campos son calculados, sin columna.

El resto queda en nivel 3 hasta que la unidad lo mida al implementar.

## Orden que se desprende

1. Renombrar `state`/`country` → `state_id`/`country_id` en `res.partner` **y**
   `res.company` a la vez, con sus consumidores. Su censo en el partner está
   por hacer, y es la unidad mayor.
2. Portar `uninstalled_l10n_module_ids` y su cómputo.
3. Portar `_update_countries` y `_update_from_terp`.

Mientras tanto se avanza en unidades de `ir.module.module` que no dependen de
esta cadena: envolver `button_install`/`button_upgrade`/`button_uninstall` con
`assert_log_admin_access`, y los campos que faltan (`description_html`,
`icon_image`, `icon_flag` y los tres `*_by_module`).

## Censo ampliado del renombre (subagente de solo lectura, 2026-11-29)

Verificado por mí antes de escribirlo:

- `ResPartner.state`/`country` (`res_partner.py:511-521`) son FK
  almacenadas sin `db_column`, con `related_name='partners'`; sus columnas
  ya se llaman `state_id`/`country_id`. Renombrar el campo exige
  `db_column` (forma C, como `crm_lead.py:543-554`) y una migración sólo de
  estado.
- `ResCountryState.country` (`res_country.py:293-297`) es `country_id` en
  la fuente (`odoo19c: odoo/addons/base/models/res_country.py:204`). Entra
  en el mismo cambio: hoy `res_partner.py:1299-1300` compara
  `self.country_id` (entero) con `self.state.country_id` (entero). Si sólo
  se renombra el partner, la comparación mezcla registro y entero y deja de
  funcionar sin error.
- `scripts/fk_naming_baseline.txt:601,608,610` lista las tres FK; salen del
  baseline al migrar.

En nivel 3, hasta que la unidad lo mida al implementar:

- 29 líneas de producción en 14 archivos de `addons/` y 26 accesos
  `self.(country|state)(_id)` en modelos de partner y compañía. Los usos de
  `country_id`/`state_id` como entero (`account_fiscal_position.py`,
  `base_geolocalize`, `account_edi_xml_ubl_20.py:655`) pasan a
  `country_id_id` o a comparar registros.
- 7 `getattr(..., 'country')` que devolverían `None` en silencio si el
  atributo desaparece.
- `addons/portal/controllers/serializers.py:30-31` traduce
  `state_id`→`state`; sobra tras el renombre.
- Tests: 107 líneas en 45 archivos con ruido de otros modelos
  (`ResCity`, estados de flujo); se clasifican a mano al implementar.
- No se renombran: `res.bank` `state`/`country` (la fuente también los
  llama así), `res_device.country` (Char), y los `state` de selección.

Riesgo inferido, no medido: si `orm/fields.py` fuerza `copy=False` sólo
para un campo llamado exactamente `state`, el partner lo perdería al pasar
a `state_id`. Se mide al implementar.

Orden revisado: renombrar a la vez `ResCountryState.country`,
`ResPartner.state`/`country` y `ResCompany.state`/`country`, con sus
consumidores y tests, en una unidad propia; después,
`uninstalled_l10n_module_ids`; después, `_update_countries`,
`_update_from_terp` y `update_list`.
