# Adopción de BaseModel en `ir.ui.menu`

Unidad `basemodel-adoption-ir-ui-menu-0397` (TASK-API-0397). Fuente:
`odoo19c: odoo/addons/base/models/ir_ui_menu.py` (`odoo-tools@abe4040ec1`).
Puerto: `src/addons/base/models/ir_ui_menu.py`.

## Contrato de la fuente (por símbolo)

| Símbolo | Fuente | Contrato |
|---|---|---|
| `MENU_ITEM_SEPARATOR` | `:12` | `"/"` |
| `NUMBER_PARENS` | `:13` | `re.compile(r"\(([0-9]+)\)")` |
| atributos de clase | `:17-21` | `_name`, `_description`, `_order`, `_parent_store`, `_allow_sudo_commands` |
| `_compute_complete_name` | `:43-46` | `@api.depends('name', 'parent_id.complete_name')`; `menu._get_full_name()` |
| `_get_full_name` | `:48-55` | corte `'...'` en `level <= 0`; separador `MENU_ITEM_SEPARATOR` |
| `_read_image` | `:57-66` | lee el icono de `module,path` |
| `_check_parent_id` | `:68-71` | `@api.constrains('parent_id')`; `self._has_cycle()` → `ValidationError` |
| `_visible_menu_ids` | `:73-135` | `@api.model`, `@tools.ormcache('frozenset(self.env.user._get_group_ids())', 'debug')`, firma `(self, debug=False)`; lee el usuario de `self.env`; `search_fetch` con `with_context({})` y `.sudo()`; un ítem visible arrastra a sus ancestros; devuelve `frozenset` |
| `_filter_visible_menus` | `:137-143` | `self.filtered(lambda menu: menu.id in visible_ids)` con `debug` de `request.session` |
| `_compute_display_name` | `:145-148` | `menu.display_name = menu._get_full_name()` |
| `create` | `:150-156` | `@api.model_create_multi`; `self.env.registry.clear_cache()` |
| `write` | `:158-162` | `self.env.registry.clear_cache()` |
| `_compute_web_icon_data` | `:164-177` | icono de imagen |
| `unlink` | `:179-188` | desprende los hijos directos (`write({'parent_id': False})` con `active_test=False`), `clear_cache()`, `super().unlink()` |
| `copy` | `:190-199` | sufijo `(N)` con `NUMBER_PARENS` |
| `get_user_roots` | `:201-208` | `@api.model`; `self.search([('parent_id', '=', False)])._filter_visible_menus()` |
| `_load_menus_blacklist` | `:210-211` | `return []` |
| `load_menus_root` | `:213-232` | `@api.model`, `@tools.ormcache('self.env.uid', 'self.env.lang')` |
| `load_menus` | `:234-313` | `@api.model`, `@tools.ormcache('self.env.uid', 'debug', 'self.env.lang')`, firma `(self, debug)` |
| `_get_menuitems_xmlids` | `:315-324` | `{res_id: complete_name}` de `ir.model.data` |

## Medido en el puerto

- `IrUiMenu(TimeStampedModel)` con `objects = CapabilityPrunedMenuManager()`.
  El manager lleva `_load_menus_blacklist()`, `_visible_menu_ids(user,
  capabilities, superadmin=False)`, `_filter_visible_menus(user,
  capabilities, superadmin=False)`, `load_menus(user, capabilities,
  superadmin=False)` y `load_menus_tree(...)`. El docstring del módulo los
  pone en el manager porque «no hay registry» ni recordset. Con `BaseModel` ya
  hay los dos: esa razón no se sostiene.
- La caché es de Django con una generación (`_menu_epoch`,
  `_bump_menu_epoch`); la fuente usa `ormcache` y
  `registry.clear_cache()`, que este árbol ya porta (`tools/cache.py`,
  `orm/registry.py`).
- `website.WebsiteMenu(models.BaseModel, TimeStampedModel)` comparte
  `CapabilityPrunedMenuManager` y `_bump_menu_epoch`. Esa compartición es una
  divergencia ya declarada en el docstring del manager: en la fuente
  `website.menu` no tiene `_visible_menu_ids`.
- Las extensiones `hr` y `hr_recruitment` de `_load_menus_blacklist` reciben
  `(cls, user)` porque la base no tenía `self.env.user`. La fuente tiene
  `def _load_menus_blacklist(self)` con `super()` y `self.env.user`. La de
  `hr` además releva en lugar de combinar.
- `web` cuelga `load_web_menus(self, user, capabilities, superadmin)` sobre
  el manager. La fuente: `load_web_menus(self, debug)` sobre `ir.ui.menu`.
- ACL igual a la fuente (`ir_model_access.py:238-239`): lectura
  `group_user` y todo para `group_system`.
- Faltan `_check_parent_id`, `_compute_display_name`, `copy`, el
  desprendimiento de hijos de `unlink`, `get_user_roots`, `load_menus_root`,
  `_get_menuitems_xmlids` y las constantes `MENU_ITEM_SEPARATOR` y
  `NUMBER_PARENS`.

## Diseño

1. `class IrUiMenu(models.BaseModel, TimeStampedModel)`, con las constantes
   de módulo de la fuente.
2. Los métodos pasan al modelo con la firma de la fuente:
   - `_load_menus_blacklist(self)` → `[]`.
   - `_visible_menu_ids(self, debug=False)` con `@api.model` y
     `@ormcache('frozenset(self.env.user._get_capability_codes())', 'debug')`.
     Es la clave de la fuente con la autorización de este árbol: DEC-11
     autoriza por capacidad, y `group` apunta a `authz.Capability`. Recorre
     `self.with_context({}).search(...)` de los activos que no están en la
     lista negra, ordenados por `id`, con `.sudo()`. El filtro por sujeto y
     la regla de ancestros son los de hoy.
   - `_filter_visible_menus(self)` con `self.filtered(...)`. `debug` sale
     `False`: no hay `request.session.debug` (ver Sucesores).
   - `load_menus(self, debug)` con
     `@ormcache('self.env.uid', 'debug', 'self.env.lang')`. La forma plana
     sigue siendo la de hoy (`route`, `key` y `capability` en lugar de
     `action_*` y `web_icon_data*`; ver Sucesores).
   - `load_menus_tree(self)` se conserva como método del modelo (clase E:
     sirve la forma anidada que consume el SPA).
   - `get_user_roots`, `load_menus_root` y `_get_menuitems_xmlids` se portan.
     `_get_menuitems_xmlids` devuelve `{id: key}`: `key` hace aquí de xmlid.
   - `create`, `write` y `unlink` llaman `self.env.registry.clear_cache()`.
     `unlink` desprende antes a los hijos directos. `save()` conserva
     `parent_path`.
   - `_check_parent_id` con `_has_cycle()` y `_compute_display_name`.
     `copy` queda para el sucesor de campos (ver abajo).
3. `authz` extiende `res.users` con `_get_capability_codes(self)`: devuelve
   `resolve_capabilities(self)` más el marcador de superadmin. Va en `authz`
   porque `base` no puede importar `authz.resolution` al cargar el módulo
   (`authz.models` importa `addons.base.models`). Es un símbolo de clase E:
   ocupa el lugar de `_get_group_ids` en la clave.
4. `CapabilityPrunedMenuManager` queda sólo para `website.menu`, con su
   generación. Su algoritmo de podado y el del modelo comparten la función
   de módulo `_prune_visible(items, capabilities, superadmin)`, para que no
   haya dos copias.
5. Consumidores: `authz/controllers/main.py` y `web/controllers/webmanifest.py`
   pasan a `env()['ir.ui.menu'].with_user(request.user).load_menus_tree()`.
   La audiencia `account` sigue usando el manager de `WebsiteMenu`. Las
   extensiones de `hr` y `hr_recruitment` pasan a `(self)` con
   `self.env.user` y `super()`. `web.load_web_menus(self, debug)` se cuelga
   del modelo. `seed_menu`, el asistente de menú y las pruebas se adaptan.

## Consumidores tocados, por símbolo

Cada fila nombra el símbolo cambiado, su contraparte en `odoo19c` (rango del
`def`) y la prueba que lo ejerce. Las de clase E no tienen espejo en la
referencia.

| Símbolo | Archivo | Fuente | Prueba |
|---|---|---|---|
| `_get_full_name` | `src/addons/base/models/ir_ui_menu.py` | `odoo19c: odoo/addons/base/models/ir_ui_menu.py:48-55` | `tests/unit/base/test_ir_ui_menu_basemodel.py` |
| `_check_parent_id` | `src/addons/base/models/ir_ui_menu.py` | `odoo19c: odoo/addons/base/models/ir_ui_menu.py:68-71` | `tests/unit/base/test_ir_ui_menu_basemodel.py` |
| `_visible_menu_ids` | `src/addons/base/models/ir_ui_menu.py` | `odoo19c: odoo/addons/base/models/ir_ui_menu.py:73-135` | `tests/unit/base/test_ir_ui_menu_basemodel.py` |
| `_filter_visible_menus` | `src/addons/base/models/ir_ui_menu.py` | `odoo19c: odoo/addons/base/models/ir_ui_menu.py:137-143` | `tests/unit/base/test_ir_ui_menu_basemodel.py` |
| `_compute_display_name` | `src/addons/base/models/ir_ui_menu.py` | `odoo19c: odoo/addons/base/models/ir_ui_menu.py:145-148` | `tests/unit/base/test_ir_ui_menu_basemodel.py` |
| `create` | `src/addons/base/models/ir_ui_menu.py` | `odoo19c: odoo/addons/base/models/ir_ui_menu.py:150-156` | `tests/unit/base/test_ir_ui_menu_basemodel.py` |
| `write` | `src/addons/base/models/ir_ui_menu.py` | `odoo19c: odoo/addons/base/models/ir_ui_menu.py:158-162` | `tests/unit/base/test_ir_ui_menu_blacklist.py` |
| `unlink` | `src/addons/base/models/ir_ui_menu.py` | `odoo19c: odoo/addons/base/models/ir_ui_menu.py:179-188` | `tests/unit/base/test_ir_ui_menu_basemodel.py` |
| `get_user_roots` | `src/addons/base/models/ir_ui_menu.py` | `odoo19c: odoo/addons/base/models/ir_ui_menu.py:201-208` | `tests/unit/base/test_ir_ui_menu_basemodel.py` |
| `_load_menus_blacklist` | `src/addons/base/models/ir_ui_menu.py` | `odoo19c: odoo/addons/base/models/ir_ui_menu.py:210-211` | `tests/unit/base/test_ir_ui_menu_blacklist.py` |
| `load_menus_root` | `src/addons/base/models/ir_ui_menu.py` | `odoo19c: odoo/addons/base/models/ir_ui_menu.py:213-232` | `tests/unit/base/test_ir_ui_menu_basemodel.py` |
| `load_menus` | `src/addons/base/models/ir_ui_menu.py` | `odoo19c: odoo/addons/base/models/ir_ui_menu.py:234-313` | `tests/unit/base/test_ir_ui_menu_blacklist.py` |
| `_get_menuitems_xmlids` | `src/addons/base/models/ir_ui_menu.py` | `odoo19c: odoo/addons/base/models/ir_ui_menu.py:315-324` | `tests/unit/base/test_ir_ui_menu_basemodel.py` |
| `save` | `src/addons/base/models/ir_ui_menu.py` | sin espejo (clase E) | `tests/unit/base/test_ir_ui_menu_basemodel.py` |
| `delete` | `src/addons/base/models/ir_ui_menu.py` | sin espejo (clase E) | `tests/unit/base/test_ir_ui_menu_basemodel.py` |
| `load_menus_tree` | `src/addons/base/models/ir_ui_menu.py` | sin espejo (clase E) | `tests/unit/base/test_ir_ui_menu_blacklist.py` |
| `load_menus._set_app_id` | `src/addons/base/models/ir_ui_menu.py` | `odoo19c: odoo/addons/base/models/ir_ui_menu.py:249-252` | `tests/unit/base/test_ir_ui_menu_consumers.py` |
| `load_menus_tree.build` | `src/addons/base/models/ir_ui_menu.py` | sin espejo (clase E) | `tests/integration/authz/test_me_menu.py` |
| `_visible_for_load` | `src/addons/base/models/ir_ui_menu.py` | sin espejo (clase E) | `tests/unit/base/test_ir_ui_menu_blacklist.py` |
| `_menu_capability_codes` | `src/addons/base/models/ir_ui_menu.py` | sin espejo (clase E) | `tests/unit/base/test_ir_ui_menu_basemodel.py` |
| `_capability_allows` | `src/addons/base/models/ir_ui_menu.py` | sin espejo (clase E) | `tests/unit/base/test_ir_ui_menu_basemodel.py` |
| `_prune_visible` | `src/addons/base/models/ir_ui_menu.py` | sin espejo (clase E) | `tests/unit/base/test_ir_ui_menu_basemodel.py` |
| `_visible_menu_ids` | `src/addons/base/models/ir_ui_menu.py (`CapabilityPrunedMenuManager`)` | sin espejo (clase E) | `tests/integration/authz/test_account_menu.py` |
| `_get_capability_codes` | `addons/authz/resolution.py` | sin espejo (clase E) | `tests/integration/authz/test_me_menu.py` |
| `apply_res_users_extensions` | `addons/authz/resolution.py` | sin espejo (clase E) | `tests/integration/authz/test_me_menu.py` |
| `ready` | `addons/authz/apps.py` | sin espejo (clase E) | `tests/integration/authz/test_me_menu.py` |
| `get` | `addons/authz/controllers/main.py` | sin espejo (clase E) | `tests/integration/authz/test_me_menu.py` |
| `_get_shortcuts` | `addons/web/controllers/webmanifest.py` | `odoo19c: addons/web/controllers/webmanifest.py:16-42` | `tests/unit/web/test_scoped_app_name.py` |
| `load_web_menus` | `addons/web/models/ir_ui_menu.py` | `odoo19c: addons/web/models/ir_ui_menu.py:12-87` | `tests/unit/base/test_ir_ui_menu_consumers.py` |
| `apply_web_extensions` | `addons/web/models/ir_ui_menu.py` | sin espejo (clase E) | `tests/unit/base/test_ir_ui_menu_consumers.py` |
| `_load_menus_blacklist` | `addons/hr/models/ir_ui_menu.py` | `odoo19c: addons/hr/models/ir_ui_menu.py:9-19` | `tests/unit/base/test_ir_ui_menu_consumers.py` |
| `_menu_by_key` | `addons/hr/models/ir_ui_menu.py` | sin espejo (clase E) | `tests/unit/base/test_ir_ui_menu_consumers.py` |
| `_wire` | `addons/hr/models/ir_ui_menu.py` | sin espejo (clase E) | `tests/unit/base/test_ir_ui_menu_consumers.py` |
| `apply_hr_ir_ui_menu_extensions` | `addons/hr/models/ir_ui_menu.py` | sin espejo (clase E) | `tests/unit/base/test_ir_ui_menu_consumers.py` |
| `_load_menus_blacklist` | `addons/hr_recruitment/models/ir_ui_menu.py` | `odoo19c: addons/hr_recruitment/models/ir_ui_menu.py:9-22` | `tests/unit/base/test_ir_ui_menu_consumers.py` |

`copy` (`:190-199`) no se porta en esta unidad: `key` hace de xmlid y es
único, así que la copia de la fuente (que no copia el xmlid) chocaría. Va al
sucesor `ir-ui-menu-fields-0397`, con `key` opcional.

### Lo que la primera ejecución de las pruebas obligó a ajustar

- `env.user` es `None` cuando no actúa nadie (fuera de una petición). La
  clave de `_visible_menu_ids` la calcula `_menu_capability_codes`, que da el
  conjunto vacío en ese caso, con el criterio `user is not None` de
  `export_data`; las extensiones de `hr` usan la misma guarda.
- La lista negra se descuenta en `load_menus` (y `load_menus_tree`), como la
  fuente (`:237-241`), y no en `_visible_menu_ids`: la clave de éste es el
  perfil de capacidades, y un veto por usuario (`hr`) la contaminaría.
- `search` comprueba el ACL de `ir.ui.menu` (lectura para `group_user`),
  como la fuente; las pruebas que leen sin usuario lo hacen con `sudo()`.

## Sucesores (no se cierran en esta unidad; se registran en el plan)

- `ir-ui-menu-group-ids-0397`: `group_ids` Many2many a `res.groups` frente a
  `group` FK a `authz.Capability` (DEC-11; lo decide el ejecutor).
- `ir-ui-menu-action-reference-0397`: `action` como `Reference` a
  `ir.actions.*` y la comprobación `ir.model.access.check` del modelo de la
  acción, frente a `route`.
- `ir-ui-menu-web-icon-data-0397`: `web_icon_data` Binary, `_read_image`,
  `_compute_web_icon_data`.
- `ir-ui-menu-fields-0397`: `name` `required`/`translate`, `complete_name`
  como campo calculado recursivo, `child_id`, y `copy` con `key` opcional.
- `request-session-debug-0397`: el `debug` de `request.session` y
  `base.group_no_one`.

## Verificación

- Pruebas nuevas en `tests/unit/base/test_ir_ui_menu_basemodel.py`:
  `_visible_menu_ids` comparte la entrada de caché entre usuarios con las
  mismas capacidades; `write` invalida; `unlink` desprende a los hijos;
  un ciclo de padres da `ValidationError`; `get_user_roots`;
  `load_menus_root`; `_get_menuitems_xmlids` y `display_name`.
- `tests/unit/base/test_ir_ui_menu_consumers.py`: vetos de `hr` y
  `hr_recruitment` sumados; `load_web_menus`.
- Se adaptan `test_ir_ui_menu_blacklist.py`, `test_me_menu.py`,
  `test_account_menu.py`, `test_model_menu_create.py` y
  `test_parent_path_check.py`.
- Lista derivada: `grep -rlE "IrUiMenu|ir\.ui\.menu|load_menus|_visible_menu_ids|seed_menu" tests`.
