# `res.currency.rate` sobre `BaseModel`

Unidad hija `basemodel-adoption-res-currency-rate-0397` del paraguas
`basemodel-adoption-0397` (TASK-API-0397).

## Contrato medido en la referencia

`odoo19c: odoo/addons/base/models/res_currency.py:346-506`:
`class ResCurrencyRate(models.Model)`, `_name`, `_description = "Currency
Rate"`, `_rec_names_search = ['name', 'rate']`, `_order = "name desc,
id"`, `_check_company_domain = models.check_company_domain_parent_of`.

- Campos: `name` (Date, requerido, indexado,
  `default=fields.Date.context_today`), `rate` (Float `digits=0`, es decir
  `numeric` sin precisión), `company_rate` e `inverse_company_rate`
  (calculados, no almacenados, con `inverse`), `currency_id` (requerido,
  `ondelete="cascade"`), `company_id` (`default=lambda self:
  self.env.company.root_id`).
- `_unique_name_per_day` y `_currency_rate_check` (objetos de tabla).
- `_sanitize_vals`, `write` y `create` (`model_create_multi`), los dos
  invalidan `res.currency.inverse_rate`.
- `_get_latest_rate`, `_get_last_rates_for_companies`, `_compute_rate`,
  `_compute_company_rate` (`@api.depends_context('company')`),
  `_inverse_company_rate` y `_onchange_rate_warning` (`@api.onchange
  ('company_rate')`), `_compute_inverse_company_rate`,
  `_inverse_inverse_company_rate`, `_check_company_id`
  (`@api.constrains('company_id')`), `_search_display_name`,
  `_get_view_cache_key`, `_get_view`.

## Estado del puerto, medido

`ResCurrencyRate(models.DefaultGetMixin, models.RecordLoaderMixin,
models.CheckCompanyMixin, models.Model)`. `company_rate` e
`inverse_company_rate` no son campos: sus cómputos e inversos devuelven
valores, y `_rate_from_vals` los resuelve a mano al crear y escribir. Los
métodos de búsqueda y de vista son `classmethod`. Consumidores de
producción fuera del archivo: `src/orm/models.py` (dos menciones en
prosa), la ACL de `ir_model_access.py` y el reexporte de `__init__.py`;
dentro del archivo, `ResCurrency._get_rates` por `cls.rates`.

## Cambios

1. `ResCurrencyRate(models.BaseModel)` con los atributos de clase de la
   fuente, `_check_company_domain` incluido.
2. `company_rate` e `inverse_company_rate` como campos calculados no
   almacenados con su `inverse`, y los métodos de la fuente sobre el
   recordset: los cómputos asignan, los inversos escriben `rate`.
   `_rate_from_vals` desaparece: la resolución la hacen los inversos,
   como en la fuente.
3. `create` y `write` con `_sanitize_vals`.
4. `_check_company_id` con `@api.constrains`; `_onchange_rate_warning`
   con `@api.onchange`; `name` con el default `context_today`.
5. `_search_display_name`, `_get_view_cache_key` y `_get_view` de
   instancia.

## Pruebas

`tests/unit/base/test_res_currency_rate_basemodel.py`: tipo y atributos de
clase; `company_rate` e `inverse_company_rate` se leen y se escriben como
campos; `_sanitize_vals` decide cuál gana; una sucursal rechaza la tasa; el
aviso del 20 %; `_get_rates` sigue resolviendo.

## La prosa heredada, validada

- El docstring de `_rate_from_vals` decía que la resolución de las tres
  tasas la hace aquí un paso explícito *«porque no hay quien dispare los
  inverse»*. Con `BaseModel` el `inverse` de un campo calculado sí se
  dispara en `create`/`write`: el paso desaparece.
- `test_the_caller_dict_is_not_mutated` fijaba como contrato que
  `_sanitize_vals` no mutara su argumento. La fuente sí lo muta y lo
  devuelve; las copias las hacen `create` y `write`.
- `_get_latest_rate` levantaba `ValidationError`; la fuente levanta
  `UserError` (`:407`).

## Medido

| Símbolo | Archivo | Fuente |
|---|---|---|
| `ResCurrencyRate` sobre `models.BaseModel` con `_check_company_domain` | `src/addons/base/models/res_currency.py` | `odoo19c: odoo/addons/base/models/res_currency.py:346-351` |
| `_default_root_company_id` (default de `company`), `name` con `context_today`, `company_rate` e `inverse_company_rate` calculados con `inverse` | ídem | `:353-377` |
| `_sanitize_vals`, `write`, `create` | ídem | `:388-402` |
| `_get_latest_rate`, `_get_last_rates_for_companies`, `_compute_rate`, `_compute_company_rate`, `_inverse_company_rate`, `_compute_inverse_company_rate`, `_inverse_inverse_company_rate`, `_onchange_rate_warning`, `_check_company_id` | ídem | `:404-477` |
| `ResCurrencyRate._rate_or_latest` (la expresión `rate or _get_latest_rate().rate or 1.0` que `_compute_company_rate` evalúa) | ídem | `:434` |
| `_search_display_name`, `_company_currency_name`, `_get_view_cache_key`, `_get_view` de instancia | ídem | `:479-506` |
| migración `0166_res_currency_rate_basemodel` | `src/addons/base/migrations/0166_res_currency_rate_basemodel.py` | `:353-377` |
| `matching_by_search_method` llama al buscador sobre el recordset de un `BaseModel` | `tests/conftest.py` | — |

Prueba: `tests/integration/base/test_res_currency_rate.py`, adaptada al
recordset: los calculados se leen como campos y se escriben con `write`.

Medido al adaptar: asignar un campo almacenado dentro de un `inverse` no
persiste en este puerto; los dos `inverse` escriben con `write`, como
`_inverse_params` de `ir.actions.client`.

## Corrección tras el gate f2-e14d62ec

El gate cayó en
`tests/unit/orm/test_read_group_select_having.py::test_sum_currency_joins_the_latest_rate`:
`BaseModel._read_group_select` hacía `self.env['res.currency.rate']()`,
que instanciaba la clase de Django; con la adopción `env[...]` devuelve un
recordset y la llamada levanta `TypeError`. La fuente no llama
(`odoo19c: odoo/orm/models.py:1953-2013`, `CurrencyRate =
self.env['res.currency.rate']` en `:1976`): se retiran los paréntesis.
Medido: ninguna otra expresión `env['<modelo adoptado>']()` en `src`,
`addons` ni `tests` para los cinco modelos de este tramo.
