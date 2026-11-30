# Adopción de BaseModel en `res.currency`: la clase, `decimal_places` y la escritura

Unidad `basemodel-adoption-res-currency-0397` (TASK-API-0397). Fuente:
`odoo19c: odoo/addons/base/models/res_currency.py:20-343`
(`odoo-tools@abe4040ec1`). Puerto: `class ResCurrency` en
`src/addons/base/models/res_currency.py`. Escrito 2026-11-30T18:56:24, antes de
tocar código. Censo de partida: `research-res-currency.md` del scratchpad de la
sesión; precedente: `basemodel-adoption-res-currency-rate.md`.

`res.currency` tiene unos cien llamadores sobre filas de clave foránea
(`round`, `is_zero`, `.decimal_places`). Las filas siguen siendo instancias de
Django tras la adopción, así que esas lecturas no cambian. La unidad mueve la
clase y la forma de la escritura, y deja la tasa y su firma con sucesor.

## Contrato de la fuente (los símbolos de esta unidad)

| Símbolo | Fuente | Contrato |
|---|---|---|
| clase | `:20` | `models.Model` de la fuente, o sea `BaseModel` aquí |
| `decimal_places` | `:39-40` | `Integer` calculado **almacenado** con `_compute_decimal_places` |
| `_compute_decimal_places` | `:162-168` | `@api.depends('rounding')`; `0 < rounding < 1` da `ceil(log10(1/rounding))`, si no `0` |
| `currency_unit_label`, `currency_subunit_label` | `:45-46` | `Char` con `translate=True` |
| `create` | `:58-63` | `@api.model_create_multi`; conmuta el grupo multi-moneda y vacía `stable` |
| `unlink` | `:66-71` | conmuta el grupo y vacía `stable` |
| `write` | `:73-81` | vacía `stable` si cambia `active`, `digits`, `name`, `position` o `symbol`; conmuta sólo si cambia `active` |
| `_toggle_group_multi_currency` | `:83-92` | `@api.model`; más de una moneda activa activa el grupo |
| `_activate_group_multi_currency`, `_deactivate_group_multi_currency` | `:94-106` | `@api.model`; `env.ref`, `_apply_group`/`_remove_group` con `sudo()` |
| `_check_company_currency_stays_active` | `:108-118` | `@api.constrains('active')`; `UserError`; salta con `install_mode` o `force_deactivate` |
| `round`, `compare_amounts`, `is_zero` | `:216-261` | `ensure_one()` |

## Medido en el puerto

- `ResCurrency(DefaultGetMixin, RecordLoaderMixin, CheckCompanyMixin,
  models.Model)`, sin `BaseModel`; `ResCurrencyRate` ya lo es.
- `decimal_places` es un `Integer` con `default=2` que `save()` rellena con
  `_compute_decimal_places()`; no es un calculado almacenado.
- `write` es un bucle de `setattr` y `save()`; conmuta y vacía siempre, que es
  más que la condición de la fuente.
- `_check_company_currency_stays_active` no lleva `@api.constrains`, lo llama
  `save()` y levanta `ValidationError` en vez de `UserError`.
- Las tres de grupo son `classmethod`; activar y desactivar no usan `sudo()`.
- `round`, `compare_amounts` e `is_zero` no llaman `ensure_one`; las etiquetas
  de unidad no llevan `translate=True`.
- `tests/unit/orm/test_environment_getitem.py:54-57` toma `res.currency` como
  ejemplo de un modelo **sin** `BaseModel`.
- ACL igual a la fuente (`security/ir_model_access.py:330-364`).

## Diseño

1. `class ResCurrency(models.BaseModel)`; los tres mixins ya entran por
   `BaseModel`. La prueba de `env[...]` sobre un modelo de Django pasa a otro
   ejemplo que siga siendo de Django.
2. `decimal_places` pasa a `fields.Integer(compute='_compute_decimal_places',
   store=True)` con `_compute_decimal_places` de la fuente:
   `@api.depends('rounding')` y el recorrido del recordset. La migración
   `0169_res_currency_basemodel` altera el campo y lo calcula sobre las filas
   existentes con `ComputeStoredFields` (precedente: `0168`). `save()` deja de
   escribirlo a mano.
3. `create`, `write` y `unlink` con el cuerpo de la fuente, incluidas las
   condiciones de `write`. `save()` sigue siendo la puerta de Django
   (`objects.get_or_create` de `res_company`, la siembra): calcula
   `decimal_places`, valida y conmuta con `self.sudo()`, porque esa puerta
   corre también sin usuario. Dentro de `create` (`ORM_CREATE_INSERTING`,
   que `models` reexporta) no conmuta ni vacía: `create` lo hace una vez por
   lote. `delete()` conserva la conmutación para `instance.delete()`.
4. `_toggle_group_multi_currency`, `_activate_group_multi_currency` y
   `_deactivate_group_multi_currency` con `@api.model` y el cuerpo de la
   fuente (`search_count`, `env.ref`). `res.groups` es todavía de Django:
   `env.ref` devuelve su fila y `_apply_group`/`_remove_group` corren sin el
   `sudo()` de recordset de la fuente; el `sudo()` queda en quien conmuta.
   El ayudante propio `_group_pair` se retira: la fuente resuelve el par en
   cada método.
5. `_check_company_currency_stays_active` con `@api.constrains('active')`,
   `UserError` con el mensaje de la fuente y las dos claves de contexto leídas
   de `self.env.context`. La consulta a `res.company` va por su manager de
   Django mientras el modelo no adopte `BaseModel`.
6. `ensure_one()` en `round`, `compare_amounts` e `is_zero`.
7. `rate_ids` devuelve el recordset inverso `rates` (≙ el `One2many` de la
   fuente, `:36`) en lugar de un `QuerySet`, y `_compute_date` toma
   `rate_ids[:1]` como `:171-173`: con la clase en `BaseModel`, el inverso de
   Django ya es un recordset y `.all()`/`.first()` dejan de existir.

## Consecuencias medidas en el subconjunto derivado (2026-11-30)

La primera ejecución del subconjunto (`grep -rlE "ResCurrency|res\.currency|
res_currency" tests`, 56 archivos) dio 9 rojos de 807; los nueve son efecto de
la adopción y se corrigen en la misma unidad:

- **Lectura de un `Many2one` hacia `res.currency`.** `Many2one.__get__`
  exige `check_access('read')` sobre un recordset de `BaseModel` fuera de
  `su` (`src/orm/fields.py`, ≙ `fetch`, `odoo19c: odoo/orm/models.py:3775-3818`).
  Seis pruebas del motor leían `company.currency.name` con un entorno sin
  usuario. La fuente prueba como superusuario (`TransactionCase`), así que
  `tests/integration/base/test_res_currency_engine.py` declara un fixture
  `superuser` de módulo (`env()(su=True)`); el permiso no es lo que miden.
- **`_invalidate_after_django_delete`** (`src/orm/models.py`) se saltaba todo
  `BaseModel` suponiendo que su `unlink` ya invalida. Un `BaseModel` borrado
  por la puerta de Django (`instance.delete()`) no pasa por `unlink`, y el
  `Many2one` del país que la base anuló con `SET NULL` seguía en caché
  (`tests/unit/base/test_base_geo.py::test_currency_fk_set_null_on_delete`).
  El receptor salta ahora sólo dentro de `unlink`, que marca
  `ONDELETE_CHECKED` alrededor de `rows.delete()`; ≙ el
  `invalidate_all(flush=False)` final de `unlink` (`odoo19c: odoo/orm/models.py:4321-4323`).
- **`env['res.currency']`** devuelve el recordset, no la clase:
  `tests/integration/test_orm/test_domain.py::test_condition_optimize_any`
  construye el valor con `Currency._search([])`, que aquí devuelve el
  `QuerySet` de Django (el `Query` de la fuente).

## Fuera de esta unidad, con sucesor

- `currency_unit_label` y `currency_subunit_label` con `translate=True`:
  dependen del almacenamiento `jsonb` de los campos traducibles
  (TASK-GEN-0060). Sucesor: `res-currency-unit-labels-translate-0397`.
- `rate`, `inverse_rate`, `rate_string`, `date` e
  `is_current_company_currency` como campos calculados con
  `depends_context`, y `rate_ids` como `One2many`: hoy son propiedades y
  `_compute_current_rate` toma parámetros. Sucesor:
  `res-currency-rate-fields-0397`.
- `_get_rates` con la firma `(self, company, date)` y el SQL de la fuente, y
  `_get_conversion_rate` con `with_company` y contexto: dos llamadores de
  producción y siete pruebas. Sucesor: `res-currency-get-rates-contract-0397`.
- `get_all_currencies` sobre `@ormcache(cache='stable')` y `search_fetch`.
  Sucesor: `res-currency-all-currencies-ormcache-0397`.
- `_get_view_cache_key` y `_get_view` con el contrato `(arch, view)` de la
  fuente. Sucesor: `res-currency-get-view-contract-0397`.

## Pruebas

Nuevo `tests/unit/base/test_res_currency_basemodel.py`:

- `decimal_places` se calcula al crear por el recordset y por
  `objects.create`, y sigue a `rounding` al escribirlo.
- en un registro de `new()`, cambiar `rounding` recalcula `decimal_places`:
  es el único camino sin `save()`, que recalcula en cada escritura y por eso
  no deja ver si `@api.depends` dispara.
- `create` con dos monedas activas activa el grupo multi-moneda; `write` que
  desactiva una lo retira.
- desactivar la moneda de una empresa da `UserError`, y no la da con
  `force_deactivate` en el contexto.
- `round` sobre un recordset vacío da `ValueError` (`ensure_one`); sobre dos
  monedas lo daría la lectura de `rounding` aun sin `ensure_one`.

Controles de anulación (medidos 2026-11-30, cada uno sobre las tres
pruebas de moneda):

- quitar `@api.depends('rounding')` hace caer la de `new()` y ninguna más;
- quitar `force_deactivate` del constraint hace caer la nueva y la del motor;
- quitar `ensure_one` de `round` hace caer la del recordset vacío;
- devolver el receptor `post_delete` a saltar todo `BaseModel` hace caer
  `test_currency_fk_set_null_on_delete`.

Las dos primeras versiones de las pruebas de `depends` y de `ensure_one` no
discriminaban: seguían en verde con la guarda retirada.

Pruebas adaptadas: `tests/integration/base/test_res_currency_engine.py`
(`UserError` del constraint y la conmutación desde el recordset) y
`tests/unit/orm/test_environment_getitem.py`, que toma `res.company` como
ejemplo de modelo de Django.

Subconjunto derivado: `grep -rlE "ResCurrency|res\.currency|res_currency"
tests`, más este archivo.
