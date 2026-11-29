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
