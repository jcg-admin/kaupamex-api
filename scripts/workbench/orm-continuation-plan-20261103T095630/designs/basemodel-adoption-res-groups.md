# Adopción de BaseModel en `res.groups`: la clase, su escritura y sus restricciones

Unidad `basemodel-adoption-res-groups-0397` (TASK-API-0397). Fuente:
`odoo19c: odoo/addons/base/models/res_groups.py:9-397`
(`odoo-tools@abe4040ec1`). Puerto: `class ResGroups` en
`src/addons/base/models/res_groups.py:144-1023`. Escrito 2026-12-01T01:23:41, antes de tocar
código. Censo de partida: `research-res-groups.md` del scratchpad de la sesión
(investigación de sólo lectura). Precedentes: `basemodel-adoption-ir-ui-view.md`
y `basemodel-adoption-res-currency.md`.

## Contrato de la fuente (los símbolos de esta unidad)

| Símbolo | Fuente | Contrato |
|---|---|---|
| clase | `:9-14` | `models.Model`; `_rec_name = 'full_name'`, `_order = 'privilege_id, sequence, name, id'` |
| `_check_disjoint_groups` | `:82-86` | `@api.constrains('implied_ids', 'implied_by_ids')`; vacía `groups` y comprueba los usuarios de `all_implied_by_ids` |
| `_check_inherited_view_groups` | `:88-90` | `@api.constrains('view_access')`; `view_access._check_groups()` |
| `_check_user_disjoint_groups` | `:92-112` | `@api.constrains('user_ids')` |
| `_unlink_except_settings_group` | `:114-119` | `@api.ondelete(at_uninstall=False)` |
| `_search` | `:167-175` | `@api.model`; orden `full_name` en Python, si no `super()._search` |
| `copy_data` | `:177-182` | lista de valores; `name` con `(copy)` |
| `write` | `:184-201` | `UserError` con nombre que empieza por `-`; `call_cache_clearing_methods`; vacía `groups` si cambian `implied_ids`/`implied_by_ids` |
| `create` | `:297-301` | `@api.model_create_multi`; vacía `groups` |
| `unlink` | `:303-306` | vacía `groups` |
| `_apply_group`, `_remove_group` | `:308-320` | `write({'implied_ids': [Command.link/unlink]})` |

## Medido en el puerto

- `ResGroups(models.CopyMixin, TimeStampedModel)` (`:144`), sin `BaseModel`.
- `_search(cls, queryset=None, order=None)` (`:357-381`) choca con
  `BaseModel._search(cls, domain, offset, limit, order, …)`
  (`src/orm/models.py:9145`), al que llama `search()`: adoptar sin
  reescribirlo rompería toda búsqueda sobre grupos.
- Los tres `_check_*` no llevan `@api.constrains`. El docstring de
  `_check_disjoint_groups` afirma que lo llama el receptor `m2m_changed` de
  `res_users.py:3506-3535`, y ese receptor sólo vacía cachés: nada lo llama.
- `_unlink_except_settings_group` no lleva `@api.ondelete`; lo llama `delete()`.
- No hay `write`: faltan el `UserError` del nombre, `call_cache_clearing_methods`
  y el vaciado condicional.
- `copy_data(self, default=None, seen=None)` devuelve un dict (forma de
  `CopyMixin`); la fuente, una lista.
- `_apply_group`/`_remove_group` (`:982`, `:993`) escriben con el gestor de
  Django.
- ACL igual a la fuente (csv `:67-68` ↔ `security/ir_model_access.py:372-378`);
  no hay `ir.rule` sobre `res.groups` en ninguno de los dos.

## Consecuencias de la adopción que la unidad corrige

Con la clase en `BaseModel`, un x2many entre dos `BaseModel` se lee como
recordset (sin `add`, `remove`, `all`, `filter`, `values_list`), y
`group.user_ids` —`res.users` sigue siendo de Django— como `QuerySet` de
usuarios, sin `add`/`remove`. Los lectores pasan a la forma de recordset
(`.ids` en lugar de `.values_list('pk')`) y los escritores a `related_manager` o
a `write` con `Command`:

- `src/addons/base/models/res_groups.py` (`:424`, `:548-550`, `:648`, `:673`,
  `:878`, `:895`, `:905`, `:991-1002`);
- `src/addons/base/models/res_users.py:1582,2419`;
- `src/addons/base/data/res_groups_data.py:248` (la siembra viva);
- `src/addons/base/models/ir_rule.py:515,612`, `ir_actions.py:2269,3003`,
  `ir_actions_report.py:958`, `ir_embedded_actions.py:211-216`;
- `addons/account/models/res_users.py:126`,
  `addons/authz_timeout/models/res_groups.py:326`,
  `addons/stock/models/stock_warehouse.py:2117,2135,2137`,
  `addons/hr_recruitment/models/res_users.py:62,96`,
  `addons/website/models/website_page.py:837`,
  `addons/html_editor/models/ir_ui_view.py:621-624`.

El subconjunto derivado mide qué más aparece; lo que aparezca se corrige aquí.

## Medido en el subconjunto derivado (después del diseño)

Tres ejecuciones del subconjunto destaparon consumidores que la sección
anterior no listaba. Cada uno se corrige aquí, con la forma de la fuente:

- `res_users.py` lee `all_group_ids` (un `Many2many` calculado hacia
  `res.groups`) en `_compute_share`, `_get_group_ids` y
  `_check_disjoint_groups` con métodos de `QuerySet`: pasan a `.ids` y al
  recorrido del recordset.
- **El acceso**. Leer un campo de un grupo ahora comprueba `check_access`. La
  fuente lo evita en tres sitios sin escribirlo, porque su entorno ya va en
  `sudo`, y el puerto lo hace explícito:
  - `env.user` es el usuario en `sudo`
    (`odoo19c: odoo/orm/environments.py:208-213`): `_check_expiration_date`
    lee `api_key_duration` sobre `actor.all_group_ids.sudo()`;
  - `_get_user_type_groups` devuelve `self.sudo().browse(...)` (`:287`): el
    puerto devuelve el recordset en `sudo`, y `_check_disjoint_groups` de
    `res.users` intersecta con él como `user.all_group_ids &
    user_type_groups` (`res_users.py:540-543`);
  - `_activate_group_multi_currency` y `_deactivate_group_multi_currency`
    llaman a `group_user.sudo()._apply_group(...)`
    (`res_currency.py:94-106`): el puerto recupera ese `sudo()`.
- `test_related_many2many_end_of_chain` usaba `res.groups.implied_ids` como
  ejemplo de `Many2many` de Django; pasa a `res.users.company_ids`.

Las pruebas que la fuente corre como superusuario (`TransactionCase`) y aquí
miden copia, borrado o restricciones de grupos llevan la fixture `superuser`.

Controles de anulación de estas tres correcciones: quitar cada `sudo()` hace
caer, respectivamente, `test_generate_stays_open_for_a_portal_user`, las
pruebas de `test_res_users_constraints.py` y
`test_decimal_places_is_computed_on_create_and_follows_rounding`.

### Consumidores que pasan a la forma de recordset, uno por uno

| Símbolo | Fuente | Cambio | Prueba |
|---|---|---|---|
| `ResGroups._compute_all_implied_by_ids` | `odoo19c: odoo/addons/base/models/res_groups.py:261-265` | la clausura asigna un recordset (`self.browse(...)`) | `tests/unit/orm/test_contract_res_groups_implied_reference.py`, `tests/integration/base/test_res_groups_port.py` |
| `ResGroups._inverse_all_user_ids` | `odoo19c: odoo/addons/base/models/res_groups.py:228-240` | escribe `user_ids` con `related_manager`, que su función interna `users_manager` devuelve | `tests/integration/base/test_res_groups_port.py` |
| `ResUsers._compute_all_group_ids` | `odoo19c: odoo/addons/base/models/res_users.py:447-449` | la clausura se lee con `.ids` | `tests/unit/base/test_res_users_group_cache.py` |
| `_activate_group_account_secured` | `odoo19c: addons/account/models/res_users.py:26-38` | `group.sudo()._apply_group(secured)`, como la fuente | `tests/unit/account/test_account_secured_group.py` (nueva) |
| `_get_lock_timeouts` | `odoo19c: addons/auth_timeout/models/res_groups.py:193` | recorre `all_implied_ids` como recordset | `tests/unit/authz_timeout/test_res_groups.py` |
| `create_recruitment_interviewers`, `remove_recruitment_interviewers` | `odoo19c: addons/hr_recruitment/models/res_users.py:10-37` | escriben `user_ids` del grupo con `related_manager` | `tests/unit/hr_recruitment/test_hr_job_basemodel.py`, `tests/unit/hr_recruitment/test_hr_applicant_basemodel.py` |
| `get_related_views` | `odoo19c: addons/html_editor/models/ir_ui_view.py:426` | recorre `groups` como recordset | `tests/unit/website/test_website_ir_ui_view.py` |
| `StockWarehouse._implied_groups_of_base_user`, `StockWarehouse._set_implied_group` | `odoo19c: addons/stock/models/stock_warehouse.py:322-336` | lectura con `get_external_id` y escritura con `related_manager` | `tests/unit/stock/test_stock_warehouse_implied_groups.py` (nueva) |
| `WebsitePage._get_page_info` | `odoo19c: addons/website/models/website_page.py:467` | lee los grupos de la vista como recordset | `tests/unit/website/test_website_page.py` |

`StockWarehouse._implied_groups_of_base_user` llamaba a
`IrModelData.xmlid_of`, que no existe en el árbol: ninguna prueba lo
ejercitaba y el método lanzaba `AttributeError` desde antes de esta unidad.
La prueba nueva lo destapó; el método pasa a `get_external_id`
(`odoo19c: odoo/orm/models.py:5716-5735`), como la lectura de
`group_user.implied_ids` de la fuente.

### Lo que F2 de `47fb84b4` añadió (`outputs/gates/f2-47fb84b4`, rojo)

El subconjunto derivado no casaba `.groups` sobre otros modelos, y F2 encontró
tres pruebas de siembra de `ir.rule` que leían `rule.groups` con
`values_list` (`tests/unit/base/test_res_device_rules.py`,
`tests/unit/base/test_properties_base_definition_basemodel.py`,
`tests/unit/base/test_base_security_rule_seed.py`): pasan a `.ids` y `len()`.
El barrido ampliado sobre `src`, `addons` y `tests`
(`\.(groups|group_ids|implied_ids|…)\.(values_list|all|filter|add|…)\(`) no
encontró más lectores de recordset con métodos de `QuerySet`.

Ese barrido destapó además que `get_related_views`
(`odoo19c: addons/html_editor/models/ir_ui_view.py:426-439`) leía
`actor.groups`, que `res.users` no tiene: con cualquier usuario autenticado
lanzaba `AttributeError`. La fuente usa `self.env.user.group_ids`, y el puerto
lee ahora los grupos directos del usuario. Prueba nueva:
`tests/unit/html_editor/test_get_related_views.py`; con la línea anterior caen
sus dos casos.

## Diseño

1. `class ResGroups(models.BaseModel, TimeStampedModel)`; `CopyMixin` entra por
   `BaseModel`. Sin migración si `makemigrations --check` no detecta cambio
   (se mide).
2. `_search` con la firma y el cuerpo de la fuente (`:167-175`).
3. `copy_data` devuelve la lista, con `(copy)` en el nombre.
4. `write`, `create` y `unlink` con los cuerpos de la fuente; `save()` y
   `delete()` quedan como la puerta de Django, sin repetir lo que hacen ellos.
5. Los tres `_check_*` con su `@api.constrains` sobre el recordset, y
   `_unlink_except_settings_group` con `@api.ondelete(at_uninstall=False)`; el
   docstring falso de `_check_disjoint_groups` se corrige.
6. `_apply_group`/`_remove_group` con `write` y `Command.link`/`Command.unlink`.
7. Los cierres transitivos y los consumidores de la sección anterior, a la
   forma de recordset.

## Fuera de esta unidad, con sucesor

| Sucesor | Cubre |
|---|---|
| `res-groups-name-comment-translate-0397` | `translate=True` en `name` y `comment` (depende de TASK-GEN-0060) |
| `res-groups-relation-columns-0397` | columnas de la fuente en las tablas de relación (`gid`/`hid`/`uid`, `group_id`/`view_id`, `group_id`/`rule_group_id`) |
| `res-groups-privilege-id-field-name-0397` | el campo `privilege` con su nombre de la fuente `privilege_id` |
| `res-groups-computed-fields-0397` | `disjoint_ids`, `all_user_ids`, `all_users_count`, `view_group_hierarchy` como campos calculados |
| `res-groups-model-methods-recordset-0397` | las funciones de clase a `@api.model`; firma de `_search_all_user_ids`; clave `self.env.lang` de `_get_view_group_hierarchy` |
| `res-groups-user-type-xmlids-0397` | `_get_user_type_groups` por id externo |
| `res-groups-menu-access-0397` | `menu_access` (ligado a la tarea #86) |

## Pruebas

Nuevo `tests/unit/base/test_res_groups_basemodel.py`:

- `write({'implied_ids': …})` que haría a un usuario de dos tipos dispara
  `_check_disjoint_groups`;
- `write({'name': '-x'})` da `UserError`;
- `search([...], order='full_name')` ordena por el nombre completo;
- `copy()` lleva `(copy)` en el nombre;
- `_apply_group` y `_remove_group` enlazan y desenlazan la implicación.

Controles de anulación, medidos (cada mutación se restauró desde su copia y
el subconjunto se repitió con `PYTHONDONTWRITEBYTECODE=1`):

| Mutación | Cae | Sobrevive |
|---|---|---|
| sin `@api.constrains('implied_ids', 'implied_by_ids')` | `test_writing_an_implication_runs_the_disjoint_check` | los otros 4 |
| sin el `UserError` del `-` en `write` | `test_a_name_starting_with_a_dash_is_refused` | los otros 4 |
| `_search` renombrado | `test_search_orders_by_full_name` | los otros 4 |
| `copy_data` renombrado | `test_copy_names_the_duplicate` | los otros 4 |
| sin `.sudo()` en `_check_expiration_date` | `test_generate_stays_open_for_a_portal_user`, `test_generate_inserts_below_the_orm` | los otros 5 de su archivo |
| sin `.sudo()` en `_get_user_type_groups` | las 4 pruebas de la restricción de tipos en `test_res_users_constraints.py` | las otras 13 |
| sin `.sudo()` en `_activate_group_multi_currency` | `test_decimal_places_is_computed_on_create_and_follows_rounding` | los otros 4 |

`_apply_group`/`_remove_group` no llevan control propio: su prueba mide la
arista que escribe `write`, que ya cubre el resto de la suite de `write`.

Subconjunto derivado: `grep -rlwE "ResGroups" tests` más
`grep -rlE "res\.groups|implied_ids|implied_by_ids|view_access|_apply_group" tests`.
