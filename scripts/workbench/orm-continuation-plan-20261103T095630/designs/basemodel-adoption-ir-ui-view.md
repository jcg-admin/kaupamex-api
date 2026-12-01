# Adopción de BaseModel en `ir.ui.view`: la clase, su escritura y sus restricciones

Unidad `basemodel-adoption-ir-ui-view-0397` (TASK-API-0397). Fuente:
`odoo19c: odoo/addons/base/models/ir_ui_view.py:139-2643`
(`odoo-tools@abe4040ec1`). Puerto: `class IrUiView` en
`src/addons/base/models/ir_ui_view.py`. Escrito 2026-12-01T00:52:17, antes de tocar
código. Censo de partida: `research-ir-ui-view.md` del scratchpad de la sesión
(investigación de sólo lectura). Precedentes: `basemodel-adoption-res-currency.md`
y `basemodel-adoption-ir-model-access.md`.

`ir.ui.view` tiene 116 métodos en la fuente (`scripts/census_class.py`) y 20 en
el puerto. Esta unidad mueve la clase, la escritura y las dos restricciones; la
combinación de vistas, la validación de `arch`, la caché de plantillas y el
renderizado quedan con sucesor.

## Contrato de la fuente (los símbolos de esta unidad)

| Símbolo | Fuente | Contrato |
|---|---|---|
| clase | `:139` | `models.Model`, o sea `BaseModel` aquí; `_order = "priority,name,id"` |
| `_check_groups` | `:537-543` | `@api.constrains('group_ids', 'inherit_id', 'mode')` sobre el recordset |
| `_check_000_inheritance` | `:545-550` | `@api.constrains('inherit_id')`; `_has_cycle('inherit_id')` |
| `_compute_defaults` | `:562-568` | el `mode` por defecto según `inherit_id` |
| `_validate_xml_encoding` | `:585-590` | rechaza un `arch` con declaración de codificación |
| `create` | `:592-642` | `@api.model_create_multi`: infiere `type`, `key` (`gen_key.`), `name`; `arch_prev`; `install_filename`; `clear_cache('templates')`; `_check_xml` |
| `write` | `:644-666` | `arch_updated`; borra `ir.ui.view.custom`; `clear_cache('templates')`; `arch_prev` salvo `no_save_prev`; `_compute_defaults`; `_check_xml` |
| `unlink` | `:668-673` | `_force_unlink` borra `inherit_children_ids`; `clear_cache('templates')` |
| `copy_data` | `:678-685` | `key` con sufijo de uuid |
| `default_view` | `:688-698` | `@api.model`; dominio de `_get_default_view_domain` (`:700-702`) |
| `_get_inheriting_views` | `:724` | privado |

## Medido en el puerto

- `IrUiView(models.DefaultGetMixin, TimeStampedModel)` (`:271`), sin `BaseModel`.
- `_check_groups` (`:424-449`) sin `@api.constrains`; lo llaman a mano y
  `ResGroups._check_inherited_view_groups` (`res_groups.py:415-425`) por fila.
- `_check_000_inheritance` vive en `clean()` (`:454-470`) con
  `while node is not None`.
- No existen `create`, `write`, `unlink` ni `copy_data`; `save()`
  (`:472-530`) lleva `arch_prev`, `arch_updated` y la purga de vistas
  personalizadas, sin la inferencia de `create`, `_compute_defaults` ni el
  vaciado de `templates`.
- `default_view` es `classmethod` y devuelve `None`; `_get_inheriting_views`
  está publicado como `inheriting_views` (`:600`), contra H-API-581.
- ACL igual a la fuente (`security/ir_model_access.py:240-241`, csv `:35-36`).

## Consecuencias de la adopción que la unidad corrige

Con la clase en `BaseModel`, un `Many2one` nulo se lee como recordset vacío y
un inverso hacia otro `BaseModel` como recordset (`src/orm/models.py`):

- `clean()` (`:463`) y `root_view` (`:596`) recorren `inherit_id` con
  `while node is not None`; un recordset vacío no es `None`, así que el bucle
  no termina por esa condición. Pasan a la condición de recordset.
- `addons/website/models/ir_ui_view.py:429` hace lo mismo.
- `.inherit_children_ids.all()` (`addons/html_editor/models/ir_ui_view.py:525`,
  `addons/website/models/ir_ui_view.py:453`) y los inversos `page_ids`
  (`addons/website/models/ir_ui_view.py:412`,
  `addons/website/models/website_page.py:522-523`) dejan de ser gestores.

Se miden con el subconjunto derivado; las que aparezcan se corrigen en la unidad.

## Diseño

1. `class IrUiView(models.BaseModel, TimeStampedModel)`. **Sin migración:**
   `makemigrations --check` no detecta cambio de estado (medido 2026-12-01
   en el árbol de la unidad). La primera redacción citaba `0144` como
   precedente de una migración sólo de estado, y `0144` renombra campos,
   tablas y columnas: no lo era.
2. `_check_000_inheritance` con `@api.constrains('inherit_id')` y
   `_has_cycle('inherit_id')`; `clean()` la llama para la validación de
   formulario de Django, en lugar de recorrer `inherit_id` a mano.
3. `_check_groups` con `@api.constrains('groups', 'inherit_id', 'mode')` sobre
   el recordset; sigue invocable por fila para `res_groups.py:424`.
4. `create` y `write` con el cuerpo de la fuente salvo `_check_xml` y el
   `arch` calculado; `_compute_defaults` y `_validate_xml_encoding`.
   `save()` queda como la puerta de Django (`save(from_file=..., save_prev=...)`)
   y no actúa dentro de `create` (`ORM_CREATE_INSERTING`) ni de `write`, que
   llama a `super().write` con la clave de contexto `_ir_ui_view_writing`: si
   actuara, guardaría `arch_prev` aun con `no_save_prev` y marcaría
   `arch_updated` en cada escritura de `arch_db`.
5. `unlink` con la cascada de `_force_unlink` y el vaciado de `templates`.
6. `copy_data` con el sufijo de `key`.
7. `default_view` con `@api.model` y `_get_default_view_domain`.
8. `inheriting_views` pasa a `_get_inheriting_views` (≙
   `IrUiView._get_inheriting_views` (`:724`)), y `_get_hierarchy`, su único
   llamador, lo invoca con ese nombre; la combinación que lo usa la mide
   `tests/integration/base/test_ir_ui_view_combine.py`.
9. Los recorridos de `inherit_id` y los inversos de la sección anterior pasan a
   la forma de recordset.

## Fuera de esta unidad, con sucesor

| Sucesor | Cubre |
|---|---|
| `ir-ui-view-arch-compute-fields-0397` | `arch`/`arch_base` calculados con inverso; `arch_db` con `translate=xml_translate` (depende de TASK-GEN-0060) |
| `ir-ui-view-xml-id-model-data-0397` | `xml_id`, `model_data_id` con su búsqueda, `model_id` con inverso |
| `ir-ui-view-check-xml-validation-0397` | `_check_xml`, `_valid_inheritance`, `_validate_view`, `warning_info`, `invalid_locators` |
| `ir-ui-view-template-cache-recordset-0397` | las funciones de plantillas a `@api.model` con `Domain` y `ormcache('templates')` |
| `ir-ui-view-check-view-access-0397` | `_check_view_access` y la política `sudo` de los lectores no administradores |
| `ir-ui-view-postprocess-get-view-0397` | `postprocess_and_fields` y `_get_view`/`get_views` |
| `ir-ui-view-branding-render-0397` | marca de edición, `_render_template`, `render_public_asset` |
| `ir-ui-view-load-records-cow-0397` | `_load_records_write_on_cow` y las vistas específicas |
| `ir-ui-view-key-null-group-ids-schema-0397` | `key` nulo con índice parcial, `type` nulo, `groups` → `group_ids` con columnas `view_id`/`group_id` |
| `ir-ui-view-update-field-translations-0397` | `_update_field_translations` con `no_save_prev` |

Evidencia multibase: la unidad no añade migración, así que ci-multidb en modo
`clone` es admisible para ella (`multidb-gate-cost.md`, «Cuándo no sirve»).

Archivos de consumidores que la unidad adapta: `addons/website/models/ir_ui_view.py`
(`_compute_first_page_id`, `get_view_hierarchy`, `_build_hierarchy_datastructure`),
`addons/html_editor/models/ir_ui_view.py` (`_view_get_inherited_children`) y
`addons/website/models/website_page.py` (el borrado de la vista sin páginas).

## Pruebas

Nuevo `tests/unit/base/test_ir_ui_view_basemodel.py`:

- una vista que se hereda a sí misma por una cadena da error en `create`/`write`;
- `create` infiere `type` del nodo raíz del `arch` y `mode` de `inherit_id`;
- `write` de `arch_db` guarda `arch_prev` y marca `arch_updated`, y no guarda
  `arch_prev` con `no_save_prev`;
- `unlink` con `_force_unlink` borra las hijas;
- `root_view` de una vista primaria sin `inherit_id` termina.

Controles de anulación (medidos 2026-12-01 sobre las cinco pruebas nuevas):

- quitar `@api.constrains('inherit_id')` hace caer el caso recursivo y
  ninguno más;
- quitar la inferencia de `type` hace caer las cinco: todas crean sus vistas
  sin `type`, así que todas dependen de ella;
- quitar `no_save_prev` hace caer su aserción y ninguna más;
- quitar `_force_unlink` de `unlink` hace caer la cascada y ninguna más.

## Pruebas existentes adaptadas (primera ejecución del subconjunto: 17 rojos de 714)

- `default_view` es `@api.model`: `test_ir_ui_view_arch_lifecycle.py` la
  llama sobre `env()['ir.ui.view'].sudo()` y espera `False` sin vista, como
  la fuente (`:688-698`).
- Recorrer `inherit_id` lee el `Many2one` y comprueba el permiso fuera de
  `su`: `test_ir_ui_view_combine.py` y dos clases de
  `tests/unit/website/test_website_ir_ui_view.py` corren como superusuario,
  como `TransactionCase`; miden la combinación, no el permiso.
- `groups` desde un `BaseModel` es un recordset y no tiene `add`/`clear`:
  `addons/website/models/ir_ui_view.py` (`save` de la fila lateral) y las
  pruebas escriben la relación con `related_manager`.
- La prueba de superficie bloqueada de `website` admite a `base` como
  proveedor de `create`, `write`, `unlink` y `_get_inheriting_views`, que la
  fuente declara en `base` (`:593,644,668,724`), con el mismo mecanismo que
  ya admitía a `html_editor` para siete nombres.

Tras las correcciones: 714 passed, 0 failed.

Subconjunto derivado: `grep -rlwE "IrUiView" tests` más
`grep -rl "ir\.ui\.view['\"]" tests`.
