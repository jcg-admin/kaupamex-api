# `get_module_info` verbatim y `_get_icon_image` de `ir.module.module`

Sucesora de `designs/modules-manifest-class.md`. TASK-API-0397.
Referencia medida en `odoo-tools@abe4040ec1`.

## Contrato medido en la referencia

`odoo19c: odoo/addons/base/models/ir_module.py`:

- `:165-173` `get_module_info(name)`. Con una cadena devuelve
  `Manifest.for_addon(name, display_warning=False) or {}`. Con un `Manifest`
  lo devuelve tal cual. Con cualquier otra cosa, `{}`.
- `:249-272` `@api.depends('icon') _get_icon_image`:
  1. Pone `icon_image`/`icon_flag` a `''`.
  2. Por módulo con id, toma la ruta de `module.icon`; si no hay, la del
     manifest; si no hay manifest, `Manifest.for_addon('base').icon`.
  3. Le quita la `/` inicial y la abre con
     `tools.file_open(path, 'rb', filter_ext=('.png', '.svg', '.gif', '.jpeg', '.jpg'))`
     para guardarla en base64. Ante `OSError`, `''`.
  4. `icon_flag` es `get_flag(code.upper())` cuando el manifest declara un
     solo país.
- `:323-324` `icon_image = fields.Binary(string='Icon', compute='_get_icon_image')`,
  `icon_flag = fields.Char(string='Flag', compute='_get_icon_image')`.

## Estado del puerto, medido

- `get_module_info` (`ir_module.py:507-528`) declara como divergencia que
  resuelve con `load_manifest` en lugar de `Manifest.for_addon`, y su segunda
  forma acepta un `dict`, no un `Manifest`. Con `Manifest` portada
  (`dbd3cb8a`) la divergencia ya no tiene motivo.
  `tests/integration/base/test_ir_module_manifest.py:151-156` fija la forma
  del `dict`. Pasa a fijar la del `Manifest`, y el `dict` cae en la tercera
  forma (`{}`), como en la fuente.
- Sus dos llamadores, `_get_latest_version` (`:539`) y
  `test_ir_module_versions.py:41`, leen `.get('version')`. Un `Manifest` lo
  sirve igual.
- `_get_icon_image`, `icon_image` e `icon_flag` no existen. `get_flag` y
  `file_open(filter_ext=…)` existen en `tools.misc` (`:2003`, `:505`).
- Un campo calculado no almacenado no necesita migración (precedente:
  `has_iap`).

## Pruebas (RED)

`tests/unit/base/test_ir_module_icon_image.py`:

- `get_module_info('base')` es un `Manifest`; un `Manifest` se devuelve tal
  cual; un `dict` da `{}`.
- Un módulo `base` sin `icon` propio recibe en `icon_image` los bytes base64
  del icono del manifest de `base`.
- Un `icon` que no existe deja `icon_image == ''`.
- `icon_flag` está vacío para `base`, que no declara países.

## Medido

| Símbolo | Archivo | Fuente |
|---|---|---|
| `IrModule.get_module_info`, verbatim | `src/addons/base/models/ir_module.py` | `odoo19c: odoo/addons/base/models/ir_module.py:165-173` |
| `IrModule._get_icon_image` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:249-272` |
| `IrModule.icon_image`, `IrModule.icon_flag` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:323-324` |
| migración `0159_ir_module_icon_image`: help_text de `icon` | `src/addons/base/migrations/0159_ir_module_icon_image.py` | `odoo19c: odoo/addons/base/models/ir_module.py:322-324` |

Pruebas: `tests/unit/base/test_ir_module_icon_image.py` y
`tests/integration/base/test_ir_module_manifest.py`.

La migración existe porque el `help_text` de `icon` cambia para nombrar a
`icon_image`. `makemigrations --check` queda sin cambios.

## Anulaciones, medidas

Sobre `tests/unit/base/test_ir_module_icon_image.py` (6 casos), con
`annul-icon.py`. La restauración, comprobada con `cmp`, dio `True`.

| Retirado | Casos que caen |
|---|---|
| rama `Manifest` de `get_module_info` (cambiada a `dict`) | `test_get_module_info_returns_a_manifest_as_it_stands`, `test_get_module_info_gives_empty_for_a_plain_dict` |
| lectura base64 del icono (`icon_image = ''`) | `test_icon_image_reads_the_icon_file` |
| `''` ante `OSError` (cambiado a `'unreadable'`) | `test_icon_image_without_icon_falls_back_to_the_base_icon`, `test_icon_image_is_empty_for_a_missing_icon` |
| rama de cadena de `get_module_info` (devuelve `{}`) | `test_get_module_info_resolves_a_name_to_its_manifest` |
