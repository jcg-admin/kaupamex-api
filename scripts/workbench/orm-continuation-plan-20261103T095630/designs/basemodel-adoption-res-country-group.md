# Adopción de BaseModel en `res.country.group`

Unidad `basemodel-adoption-res-country-group-0397` (TASK-API-0397). Fuente:
`odoo19c: odoo/addons/base/models/res_country.py:171-195`
(`odoo-tools@abe4040ec1`). Puerto: `class ResCountryGroup` en
`src/addons/base/models/res_country_group.py`. Escrito 2026-12-01T03:49:17, antes de tocar
código, mientras F2 de `47fb84b4` corre (no se toca `src/` ni `tests/`).
Precedentes: `basemodel-adoption-res-groups.md`, `basemodel-adoption-res-currency.md`.

## Contrato de la fuente

| Símbolo | Fuente | Contrato |
|---|---|---|
| clase | `:171-173` | `models.Model`, `_name = 'res.country.group'`, `_description = "Country Group"`, sin `_order` (por tanto `id`) |
| `name` | `:175` | `Char(required=True, translate=True)` |
| `code` | `:176` | `Char(string="Code")`: sin `required` ni default, NULL cuando falta |
| `country_ids` | `:177-178` | `Many2many('res.country', 'res_country_res_country_group_rel', 'res_country_group_id', 'res_country_id')` |
| `_check_code_uniq` | `:180-183` | `unique(code)`, mensaje *The country group code must be unique!* |
| `_sanitize_vals` | `:185-188` | pone `code` en mayúsculas si viene |
| `create` | `:190-192` | `@api.model_create_multi`, sanea cada `vals` |
| `write` | `:194-195` | sanea `vals` |

## Medido en el puerto

- `ResCountryGroup(models.RecordLoaderMixin, models.Model)`, sin `_name`
  ni `_description`.
- `code` es `Char(max_length=16, blank=True, default='')`: guarda `''`
  donde la fuente guarda NULL. Con `unique(code)` dos grupos sin código
  chocarían; en la fuente no, porque NULL no colisiona en PostgreSQL.
- Sin `unique(code)`, sin `_sanitize_vals`, `create` ni `write`.
- `Meta.ordering = ['name']` donde la fuente ordena por `id`.
- `res.country` ya es `BaseModel`; `country_groups` es el `related_name`
  del M2M.

## Consecuencias de la adopción

Con las dos clases en `BaseModel`, `country.country_groups` y
`group.country_ids` se leen como recordsets. Lectores con métodos de
`QuerySet` que pasan a la forma de recordset (se mide en el subconjunto):

- `ResCountry._compute_country_group_codes`
  (`odoo19c: odoo/addons/base/models/res_country.py:162-168`):
  `self.country_groups.all()`;
- `addons/account/models/account_fiscal_position.py:301`
  (`country_groups=europe` en un filtro de Django: sigue válido);
- la siembra `res_country_data._seed`: `group.country_ids.set(...)` pasa a
  `related_manager`;
- `addons/base_vat/models/res_partner.py:740,793` y
  `addons/product/models/product_pricelist.py` leen grupos con
  `objects.filter`, que sigue válido.

## Diseño

1. `class ResCountryGroup(models.BaseModel, models.RecordLoaderMixin)`, con
   `_name` y `_description` de la fuente.
2. `code` pasa a `null=True` sin default; migración que convierte los `''`
   existentes a NULL antes de crear la restricción.
3. `Meta.constraints`: `UniqueConstraint(fields=['code'],
   name='res_country_group_check_code_uniq')` con el mensaje de la fuente.
4. `_sanitize_vals`, `create` (`@api.model_create_multi`) y `write` con
   los cuerpos de la fuente.
5. `Meta.ordering = ['id']`, que es el `_order` por omisión de `BaseModel`.
6. Los consumidores de la sección anterior, a la forma de recordset.

## Fuera de esta unidad, con sucesor

| Sucesor | Cubre |
|---|---|
| `res-country-group-name-translate-0397` | `translate=True` en `name` (depende de TASK-GEN-0060) |
| `res-country-group-relation-columns-0397` | columnas `res_country_group_id`/`res_country_id` de la tabla de relación |

## Pruebas

Nuevo `tests/unit/base/test_res_country_group_basemodel.py`:

- `create` y `write` ponen `code` en mayúsculas;
- dos grupos con el mismo `code` violan `res_country_group_check_code_uniq`;
- dos grupos sin `code` conviven (NULL);
- `search([])` ordena por `id`.

Controles de anulación: quitar `_sanitize_vals` de `create` y de `write`
hace caer su caso; quitar la restricción, el suyo; volver al default `''`,
el de los grupos sin código.

Subconjunto derivado: `grep -rlE "ResCountryGroup|res\.country\.group|country_groups|country_group_codes" tests`.
