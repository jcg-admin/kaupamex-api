# `description_html` de `ir.module.module`, con su escritor de docutils

Sucesora de `designs/ir-module-icon-image.md`. TASK-API-0397. Referencia
medida en `odoo-tools@abe4040ec1`.

## Contrato medido en la referencia

`odoo19c: odoo/addons/base/models/ir_module.py`:

- `:12-17` importa `docutils.nodes`, `docutils.core.publish_string`,
  `docutils.transforms.Transform` y `writer_aux`,
  `docutils.writers.html4css1.Writer`, `markupsafe.Markup` y `lxml.html`.
- `:107-128` `class MyFilterMessages(Transform)`: `default_priority = 870` y
  `apply` retira cada `nodes.system_message` del documento (con `findall`
  si existe y, si no, con `traverse`), registrándolo en `debug`.
- `:131-137` `class MyWriter(Writer)`: `get_transforms` devuelve
  `[MyFilterMessages, writer_aux.Admonitions]`.
- `:175-209` `@api.depends('name', 'description') _get_desc`:
  1. Un módulo sin `name` recibe `False`.
  2. Si existe `<name>/static/description/index.html`, lo abre con
     `tools.file_open(path, 'rb')`.
  3. Si no existe (`FileNotFoundError`), convierte `description` con
     `publish_string` y `MyWriter`, con cinco `settings_overrides`. Ante
     cualquier excepción, registra un aviso y usa
     `Markup('<pre><code>%s</code></pre>') % raw_description`.
  4. `_apply_description_images` pone la ruta
     `/<name>/static/description/<src>` a cada `src` relativo que no
     contenga `static/`, y sanea el resultado con `tools.html_sanitize`.
- `:279` `description_html = fields.Html('Description HTML', compute='_get_desc')`.
- `requirements.txt:16` fija `docutils==0.20.1` para Python ≥ 3.11.

## Estado del puerto, medido

- `ir_module.py:224` declara ausente `description_html`. No existen
  `MyFilterMessages`, `MyWriter` ni `_get_desc`.
- `docutils` no está en `pyproject.toml` ni en el entorno
  (`import docutils` → `ModuleNotFoundError`). `lxml` (`pyproject.toml:59`),
  `markupsafe` (`:92`) y `tools.mail.html_sanitize` (`src/tools/mail.py:586`)
  existen.
- `fields.Html` existe en el puerto.

## Lo que esta unidad hace

1. Añade `docutils==0.20.1` a `pyproject.toml`, la versión que fija la
   referencia, y actualiza `uv.lock`. Se instala después de que termine el
   gate en curso, que usa el mismo entorno.
2. Porta `MyFilterMessages`, `MyWriter`, `_get_desc` y `description_html`
   tal cual la fuente.
3. Actualiza la cobertura del docstring: faltan 3 (los `*_by_module`).

## Pruebas (RED)

`tests/unit/base/test_ir_module_description_html.py`:

- Una `description` en reST se convierte en HTML (`<h1>` o `<p>`), y los
  mensajes de sistema de docutils no aparecen en la salida.
- Un `index.html` en `static/description` del addon tiene prioridad sobre
  `description`, y un `src` relativo pasa a `/<name>/static/description/<src>`.
- Un módulo sin `index.html` y sin `description` da HTML vacío saneado.
- `MyWriter().get_transforms()` es `[MyFilterMessages, writer_aux.Admonitions]`.

## Medido

| Símbolo | Archivo | Fuente |
|---|---|---|
| `MyFilterMessages` | `src/addons/base/models/ir_module.py` | `odoo19c: odoo/addons/base/models/ir_module.py:107-128` |
| `MyWriter` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:131-137` |
| `IrModule._get_desc` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:175-209` |
| `IrModule.description_html` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:279` |
| dependencia `docutils==0.20.1` | `pyproject.toml` | `odoo19c: requirements.txt:16` |

Prueba: `tests/unit/base/test_ir_module_description_html.py`.

## Anulaciones, medidas

Sobre `tests/unit/base/test_ir_module_description_html.py` (4 casos), con
`annul-desc.py`. La restauración, comprobada con `cmp`, dio `True`.

| Retirado | Casos que caen |
|---|---|
| `MyFilterMessages` de `get_transforms` | `test_rest_description_becomes_html_without_system_messages`, `test_writer_transforms_are_the_source_ones` |
| lectura de `static/description/index.html` | `test_static_index_wins_and_relative_src_is_rewritten` |
| reescritura del `src` relativo | `test_static_index_wins_and_relative_src_is_rewritten` |

`test_a_module_without_index_or_description_gives_no_text` es control: fija
que un módulo vacío no produce mensajes de sistema, y ninguna anulación lo
tumba.

El `# noqa: BLE001` que la fuente lleva en `except Exception` no se copia:
la regla BLE no está activa aquí y el pragma sería inerte (precedente
`8c92c13d`).

## Dependencia, medida al instalar

`uv lock` resolvió `docutils v0.20.1` y `uv sync` lo instaló; la fuente
importa `writer_aux.Admonitions`, que existe en esa versión.
