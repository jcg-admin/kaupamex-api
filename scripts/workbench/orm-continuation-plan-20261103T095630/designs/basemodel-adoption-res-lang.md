# Adopción de BaseModel en `res.lang`, con el porte completo

Unidad `basemodel-adoption-res-lang-0397` (TASK-API-0397). Fuente:
`odoo19c: odoo/addons/base/models/res_lang.py` (`odoo-tools@abe4040ec1`).
Puerto: `src/addons/base/models/res_lang.py`.

## Contrato de la fuente (por símbolo)

| Símbolo | Fuente | Contrato |
|---|---|---|
| `LangData`, `LangDataDict` | `:18-46` | ya portados |
| atributos de clase | `:50-53` | `_name`, `_description`, `_order`, `_allow_sudo_commands` |
| `_disallowed_datetime_patterns` | `:55-56` | claves de `DATETIME_FORMATS_MAP` **menos `%y`** (`.remove('%y')`) |
| `_get_date_format_selection` | `:58-70` | nueve formatos con el año en curso |
| campos | `:72-97` | `date_format`, `time_format`, `week_start`, `grouping`, `direction` son `Selection` con `default`; `decimal_point`/`thousands_sep` con `trim=False` |
| `_compute_field_flag_image_url` | `:99-106` | `/web/image/res.lang/<id>/flag_image` o la bandera del país |
| `flag_image`, `flag_image_url` | `:107-108` | `Image` y `Char` calculado |
| `_name_uniq`, `_code_uniq`, `_url_code_uniq` | `:110-121` | ya en `Meta.constraints` |
| `_check_active` | `:123-127` | con el registro listo, al menos un idioma activo |
| `_check_format` | `:129-137` | rechaza las directivas de `_disallowed_datetime_patterns` |
| `_onchange_format` | `:139-154` | `%H` con `%p` pasa a `%I` y avisa |
| `_register_hook` | `:156-159` | registra un error si no hay idioma activo |
| `_activate_lang` | `:161-169` | busca con `active_test=False` y activa |
| `_activate_and_install_lang` | `:171-179` | ídem con `action_unarchive` |
| `_create_lang` | `:181-245` | crea con la información del locale (`get_locales`, `resetlocale`) |
| `install_lang` | `:247-266` | activa o crea `load_language`, y fija `ir.default` de `res.partner.lang` |
| `CACHED_FIELDS` | `:274-283` | `OrderedSet` con `flag_image_url` |
| `_get_data`, `_lang_get`, `_get_code`, `get_installed`, `_get_active_by` | `:285-330` | `@api.model`; `_get_active_by` con `@tools.ormcache('field', cache='stable')` |
| `action_unarchive` | `:334-342` | activa y carga las traducciones (`_update_translations`) |
| `create` | `:344-350` | `clear_cache('stable')`; `url_code` por defecto `iso_code` o `code` |
| `write` | `:352-389` | el código no cambia; desactivar se rechaza si lo usan usuarios o contactos; `url_code` corto al activar; `flush_all` y `clear_cache('stable')` |
| `_unlink_except_default_lang` | `:391-400` | `@api.ondelete(at_uninstall=True)`: ni `en_US`, ni el del contexto, ni uno activo |
| `unlink` | `:402-404` | `clear_cache('stable')` |
| `copy_data` | `:406-416` | `name`, `code` y `url_code` con `(copy)` |
| `format` | `:418-446` | `ensure_one`; `ValueError` sin `%`; lee el `LangData` del id y da `UserError` si no está instalado |
| `action_activate_langs` | `:449-463` | `action_unarchive` y la notificación |
| `split`, `intersperse_pat`, `intersperse` | `:465-513` | ya portados |

## Medido en el puerto

- `ResLang(models.RecordLoaderMixin, models.Model)`, sin `BaseModel`.
  `_get_data`, `_lang_get`, `_get_code`, `get_installed` y `_get_active_by`
  son `classmethod`; `format` lee `decimal_point` y `grouping` del registro
  sin pasar por `_get_data`.
- Faltan: `_get_date_format_selection`, `flag_image`, `flag_image_url` y
  su cálculo, `_check_active`, `_check_format`, `_onchange_format`,
  `_register_hook`, `_activate_lang`, `_activate_and_install_lang`,
  `_create_lang`, `install_lang`, `action_unarchive`, `create`, `write`,
  `_unlink_except_default_lang`, `unlink`, `copy_data` y
  `action_activate_langs`. `_disallowed_datetime_patterns` conserva `%y`, que
  la fuente retira.
- Los campos de selección se declararon `Char`.
- `tools.translate` no tiene `get_locales` ni `resetlocale`;
  `ir.module.module` no tiene `_update_translations` ni
  `_load_module_terms`, y no existe `TranslationImporter`.
- ACL igual a la fuente (`ir_model_access.py:379-382`).
- Consumidores: `orm/fields_textual.py`, `orm/environments.py`,
  `orm/models.py`, `tools/misc.py`, `tools/date_utils.py` y `res_users.py`
  ya leen `env['res.lang']`. `ResLang.get_installed()` y
  `ResLang._get_frontend()` (extensión de `http_routing`) se llaman sobre la
  clase en `base_setup`, `http_routing/models/ir_http.py` (6). Las lecturas
  `ResLang.objects.filter(...)` siguen siendo válidas.

## Diseño

1. `class ResLang(models.BaseModel, models.RecordLoaderMixin)`.
2. Los métodos de caché pasan a `@api.model` de instancia;
   `_get_active_by` conserva `@ormcache('field', cache='stable')`.
   `CACHED_FIELDS` pasa a la propiedad de la fuente, con `flag_image_url`.
3. Se portan los métodos que faltan con el cuerpo de la fuente, incluidos
   `flag_image` (`fields.Image`, ya portado en `orm/fields_binary.py`) y
   `flag_image_url` calculado. `_disallowed_datetime_patterns` retira `%y`.
4. Los campos de selección pasan a `fields.Selection` con la lista de la
   fuente; `date_format` con `_get_date_format_selection`. Si el tipo de
   columna cambia, va con su migración.
5. `get_locales` y `resetlocale` se portan en `tools/translate.py`.
6. `action_unarchive` se porta entero salvo la carga de traducciones:
   `_update_translations` depende de `TranslationImporter` y de los `.po`,
   que este árbol no tiene. **Bloqueado**, con sucesor
   `ir-module-update-translations-0397`.
7. Consumidores sobre la clase pasan a `env()['res.lang']`; la extensión de
   `http_routing` pasa `_get_frontend` a método de recordset.

## Consumidores tocados, por símbolo

Cada fila nombra el símbolo cambiado, su contraparte en `odoo19c` y la
prueba que lo ejerce. Las de clase E no tienen espejo en la referencia.

| Símbolo | Archivo | Fuente | Prueba |
|---|---|---|---|
| `ResConfigSettings._compute_language_count` | `addons/base_setup/models/res_config_settings.py` | `odoo19c: addons/base_setup/models/res_config_settings.py:111-115` | `tests/unit/base_setup/test_res_config_settings.py` |
| `_is_multilang_url` | `addons/http_routing/models/ir_http.py` | `odoo19c: addons/http_routing/models/ir_http.py:221-257` | `tests/unit/http_routing/test_lang_routing.py` |
| `_match` | `addons/http_routing/models/ir_http.py` | `odoo19c: addons/http_routing/models/ir_http.py:323-481` | `tests/unit/http_routing/test_lang_routing.py` |
| `_url_lang` | `addons/http_routing/models/ir_http.py` | `odoo19c: addons/http_routing/models/ir_http.py:163-208` | `tests/unit/http_routing/test_url_tools.py` |
| `get_nearest_lang` | `addons/http_routing/models/ir_http.py` | `odoo19c: addons/http_routing/models/ir_http.py:302-321` | `tests/unit/http_routing/test_lang_routing.py` |
| `_get_frontend` | `addons/http_routing/models/res_lang.py` | `odoo19c: addons/http_routing/models/res_lang.py:10-14` | `tests/unit/http_routing/test_url_tools.py` |
| `apply_res_lang_extensions` | `addons/http_routing/models/res_lang.py` | sin espejo (clase E) | `tests/unit/http_routing/test_url_tools.py` |
| `AccountEdiCommon._import_prepaid_amount` | `addons/account_edi_ubl_cii/models/account_edi_common.py` | `odoo19c: addons/account_edi_ubl_cii/models/account_edi_common.py:764-771` | `tests/unit/account_edi_ubl_cii/test_common_number_format.py` |
| `0167_res_lang_basemodel` | `src/addons/base/migrations/0167_res_lang_basemodel.py` | sin espejo (clase E) | `tests/unit/base/test_res_lang_basemodel.py` |
| `ResLang.CACHED_FIELDS` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:274-283` | `tests/unit/base/test_res_lang_data.py` |
| `ResLang._activate_and_install_lang` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:171-179` | `tests/unit/base/test_res_lang_basemodel.py` |
| `ResLang._activate_lang` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:161-169` | `tests/unit/base/test_res_lang_basemodel.py` |
| `ResLang._check_active` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:123-127` | `tests/unit/base/test_res_lang_basemodel.py` |
| `ResLang._check_format` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:129-137` | `tests/unit/base/test_res_lang_basemodel.py` |
| `ResLang._create_lang` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:181-245` | `tests/unit/base/test_res_lang_basemodel.py` |
| `ResLang._create_lang.fix_datetime_format` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:209-220` | `tests/unit/base/test_res_lang_basemodel.py` |
| `ResLang._create_lang.fix_grouping` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:222-228` | `tests/unit/base/test_res_lang_basemodel.py` |
| `ResLang._create_lang.fix_xa0` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:201-207` | `tests/unit/base/test_res_lang_basemodel.py` |
| `ResLang._get_code` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:305-307` | `tests/unit/base/test_res_lang_data.py` |
| `ResLang._get_data` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:285-299` | `tests/unit/base/test_res_lang_data.py` |
| `ResLang._lang_get` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:301-303` | `tests/unit/base/test_res_lang_data.py` |
| `ResLang._get_date_format_selection` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:58-70` | `tests/unit/base/test_res_lang_basemodel.py` |
| `ResLang._onchange_format` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:139-154` | `tests/unit/base/test_res_lang_basemodel.py` |
| `ResLang._unlink_except_default_lang` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:391-400` | `tests/unit/base/test_res_lang_basemodel.py` |
| `ResLang.action_activate_langs` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:449-463` | `tests/unit/base/test_res_lang_basemodel.py` |
| `ResLang.install_lang` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:247-266` | `tests/unit/base/test_res_lang_basemodel.py` |
| `ResLang.date_format` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:78` | `tests/unit/base/test_res_lang_basemodel.py` |
| `ResLang.decimal_point` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:96` | `tests/unit/base/test_res_lang_basemodel.py` |
| `ResLang.direction` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:77` | `tests/unit/base/test_res_lang_basemodel.py` |
| `ResLang.grouping` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:90-95` | `tests/unit/base/test_res_lang_basemodel.py` |
| `ResLang.iso_code` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:74` | `tests/unit/base/test_res_lang_basemodel.py` |
| `ResLang.thousands_sep` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:97` | `tests/unit/base/test_res_lang_basemodel.py` |
| `ResLang.time_format` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:79-82` | `tests/unit/base/test_res_lang_basemodel.py` |
| `ResLang.url_code` | `src/addons/base/models/res_lang.py` | `odoo19c: odoo/addons/base/models/res_lang.py:75` | `tests/unit/base/test_res_lang_basemodel.py` |

`tools/misc.py` (`get_lang`, `format_amount`, la fila de idioma y
`format_duration`) y `tools/translate.py` (`get_locales`, `resetlocale`)
pasan a `env['res.lang']` y a la forma de la fuente.

### Lo que la primera ejecución de las pruebas obligó a ajustar

- `flag_image` es `fields.Image`, y este árbol no lee un binario guardado en
  `ir.attachment`: `_field_read` levanta `NotImplementedError` al traer el
  campo con `search_fetch`. `flag_image`, `flag_image_url` y su cálculo
  quedan con el sucesor `binary-attachment-read-0397`, y `CACHED_FIELDS` sin
  `flag_image_url`.
- `trim=False` (`:96-97`) no tiene receptor: el `Char` de este árbol no
  recorta nunca, que es lo que la fuente pide.
- `save()` sigue vaciando la familia `stable`: `objects.create` y los datos
  de base persisten sin pasar por `create`.
- `time_format` valida la selección al escribir, como la fuente; la prueba
  de `_check_format` usa `date_format`, cuya selección es una función.
- `res.users` y `res.partner` son todavía modelos de Django: `write` cuenta
  con sus gestores, y el idioma de un usuario es el de su contacto.
- `_import_prepaid_amount` pasaba a `formatLang` el sustituto `env` de
  `account_edi_common`, que entrega clases; con `res.lang` sobre `BaseModel`
  `get_lang` necesita el entorno del ORM, que es lo que la fuente pasa
  (`self.env`).

## Sucesores

- `ir-module-update-translations-0397`: `_update_translations` y
  `_load_module_terms` con `TranslationImporter`.
- `binary-attachment-read-0397`: leer y escribir un `Binary`/`Image` en
  `ir.attachment`, y con él `flag_image`, `flag_image_url` y
  `_compute_field_flag_image_url` (`:99-108`).

## Verificación

- Pruebas nuevas en `tests/unit/base/test_res_lang_basemodel.py`, una por
  método portado.
- Lista derivada: `grep -rlE "ResLang|res\.lang|res_lang|_get_frontend|get_installed\(" tests`.
