# `ir.default` sobre `BaseModel`, con `field_id`

Unidad hija `basemodel-adoption-ir-default-0397` del paraguas
`basemodel-adoption-0397` (TASK-API-0397). Cierra también el sucesor que el
docstring del módulo nombra como tarea **#257** (la FK `field_id`).

## Contrato medido en la referencia

`odoo19c: odoo/addons/base/models/ir_default.py:13-260`:
`class IrDefault(models.Model)`, `_name`, `_description = 'Default Values'`,
`_rec_name = 'field_id'`, `_allow_sudo_commands = False`.

- Campos: `field_id` (Many2one `ir.model.fields`, requerido,
  `ondelete='cascade'`, indexado), `user_id` y `company_id` (Many2one,
  `ondelete='cascade'`, indexados), `condition` (Char), `json_value` (Char
  requerido).
- `_check_json_format` (`@api.constrains('json_value', 'field_id')`),
  `_check_accessible_field_id`, `create` (`model_create_multi`), `write`,
  `unlink`: los tres invalidan el entorno y el caché del registro; `create`
  y `write` comprueban el acceso al campo.
- `set`, `_get`, `_get_model_defaults` (`ormcache` por `uid`, empresa,
  modelo y condición, con `ORDER BY d.user_id, d.company_id, d.id`),
  `discard_records`, `discard_values`, `_get_field_column_fallbacks`,
  `_evaluate_condition_with_fallback`.

## Estado del puerto, medido

`IrDefault(models.RecordLoaderMixin, models.Model)`. El campo objetivo se
guarda como dos `Char` (`model`, `field`) en vez de `field_id`; el docstring
lo declara adaptación de forma y nombra su sucesor (#257). Los doce métodos
están portados como `classmethod` o con `save`/`delete`.

Consumidores de producto: `src/orm/models.py` (`default_get` por
`_get_model_defaults`), `src/orm/fields.py` y
`src/orm/fields_company_dependent.py` (respaldo de los campos dependientes
de empresa), `src/addons/base/models/res_config.py` (`_get`/`set`),
`addons/account/models/chart_template.py` (`set`),
`addons/http_routing/models/ir_http.py` (`_get`). Pruebas:
`tests/unit/base/test_ir_default.py` y seis más en `tests/unit/orm/`.

## La prosa heredada, validada

- *«La conversión a FK real es posible y su desenlace es la tarea #257»*:
  cierto, y esta unidad la hace. Sin `field_id` el modelo no tiene la
  forma de la fuente y `_rec_name` diverge.
- *«Volver al `ORDER BY` de la fuente sería igual de correcto contra
  PostgreSQL — es una decisión de forma»*: con la regla de porte fiel, la
  forma es la de la fuente. Se vuelve al `ORDER BY`.

## Cambios

1. `IrDefault(models.BaseModel, TimeStampedModel)` con los campos de la
   fuente: `field_id` FK a `ir.model.fields`; una migración copia cada
   `(model, field)` a la fila de `ir_model_fields` que lo describe y retira
   las dos columnas. Una fila sin campo reflejado no tiene destino: la
   migración la cuenta y falla, en vez de borrarla.
2. Los métodos de la fuente como métodos de instancia; `create`
   classmethod; `save`/`delete`/`clean` desaparecen.
3. Los consumidores de producto llaman por el entorno
   (`env['ir.default']`).

## Pruebas

`tests/unit/base/test_ir_default_basemodel.py`: tipo y atributos de clase;
`field_id` es la FK de la fuente; la migración traduce `(model, field)`;
`set`/`_get` por el entorno; `_get_model_defaults` con la precedencia del
`ORDER BY`; `create`/`write`/`unlink` invalidan el caché.

## Medido

| Símbolo | Archivo | Fuente |
|---|---|---|
| `IrDefault` sobre `models.BaseModel` con `field_id`, `user_id`, `company_id`, `condition`, `json_value` | `src/addons/base/models/ir_default.py` | `odoo19c: odoo/addons/base/models/ir_default.py:13-27` |
| `_check_json_format`, `_check_accessible_field_id`, `create`, `write`, `unlink` | ídem | `:29-78` |
| `set`, `_get`, `_get_model_defaults` (con el `ORDER BY` de la fuente), `discard_records`, `discard_values`, `_get_field_column_fallbacks`, `_evaluate_condition_with_fallback` | ídem | `:80-252` |
| migración `0165_ir_default_field_id` (`(model, field)` → `field_id`, condición vacía → `NULL`) | `src/addons/base/migrations/0165_ir_default_field_id.py` | `:20-28`, `:197` |
| `default_get` por el entorno | `src/orm/models.py` | `odoo19c: odoo/orm/models.py:1287` |
| `_field_get_company_dependent_fallback`, `_field_convert_to_column_insert`, `_field_condition_to_q_company` por el entorno | `src/orm/fields.py` | `odoo19c: odoo/orm/fields.py:796-799,1003,1374` |
| `CompanyDependent.get_company_dependent_fallback` y `get_company_dependent_fallback_sql` por el entorno | `src/orm/fields_company_dependent.py` | `odoo19c: odoo/orm/fields.py:796-799` |
| la fusión de contactos une por `f.id = ir_default.field_id` | `src/addons/base/wizard/base_partner_merge.py` | `odoo19c: odoo/addons/base/wizard/base_partner_merge.py:267-279` |
| `ChartTemplate.load` elevado (`self = self.sudo()`) y `ChartTemplate.set_property_account_defaults` con `set` por el entorno | `addons/account/models/chart_template.py` | `odoo19c: addons/account/models/chart_template.py:185,769-783` |
| `_create_inventory_loss_location`, `_create_production_location` y `_companies_without_default` (≙ `create_missing_*_location`) | `addons/stock/models/res_company.py` | `odoo19c: addons/stock/models/res_company.py:73-148` |
| `ResConfigSettings.current_values` y `ResConfigSettings.apply_values` por el entorno | `src/addons/base/models/res_config.py` | `odoo19c: odoo/addons/base/models/res_config.py` (`ir.default` `_get`/`set`) |
| `_get_default_lang` por el entorno | `addons/http_routing/models/ir_http.py` | `odoo19c: addons/http_routing/models/ir_http.py` (`ir.default._get('res.partner', 'lang')`) |

Prueba: `tests/unit/base/test_ir_default.py` (reescrita contra la API de
la fuente); consumidores `tests/unit/orm/test_default_get.py`,
`tests/unit/orm/test_field_conversion.py`,
`tests/unit/sale/test_sale_chart_template.py`,
`tests/unit/base/test_res_partner_barcode.py`.

## La prosa heredada que esta unidad corrigió en otros archivos

- `addons/stock/models/res_company.py` llamaba a `ir_default.set_default`,
  un nombre que ya no existía: el camino estaba roto sin que nadie lo
  ejerciera.
- `base_partner_merge.py` declaraba una «divergencia de unión» por el par
  de nombres; con `field_id` la unión es la de la fuente.

## Fuera de esta unidad, con su sucesor

- `filtered-domain-on-new-records-0397`: `filtered_domain` sobre un
  registro de `new()` termina en `browse` de un `NewId` (medido en el alta
  de una cuenta contable). Mientras tanto `_evaluate_condition_with_fallback`
  filtra una instancia sin guardar.
- `basemodel-unlink-discard-records-0397`: `BaseModel.unlink` de la fuente
  llama a `ir.default.discard_records` (`odoo19c: odoo/orm/models.py:4319`);
  el puerto no lo hace.
