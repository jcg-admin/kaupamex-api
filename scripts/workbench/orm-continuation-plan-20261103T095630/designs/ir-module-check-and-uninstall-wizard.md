# `_check` y `button_uninstall_wizard` de `ir.module.module`

Unidad `ir-module-check-and-uninstall-wizard-0397` (TASK-API-0397).
Referencia medida en `odoo-tools@abe4040ec1`.

## Contrato de la referencia

| Símbolo | Archivo | Fuente |
|---|---|---|
| `IrModule._check` | `src/addons/base/models/ir_module.py` | `odoo19c: odoo/addons/base/models/ir_module.py:894-897` |
| `IrModule.button_uninstall_wizard` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:683-694` |

- `_check`: por cada módulo sin `description_html`, `_logger.warning('module
  %s: description is empty!', module.name)`. Su único llamador es
  `load_module_graph` (`odoo19c: odoo/modules/loading.py:212`), antes de
  cargar los datos de un módulo que se instala o actualiza.
- `button_uninstall_wizard`: `@assert_log_admin_access`; devuelve la acción
  de ventana del asistente `base.module.uninstall`, con
  `context={'default_module_ids': self.ids}`.

## Estado del puerto, medido

Ninguno de los dos existe (recorrido AST de las clases de
`ir_module.py` contra las de la fuente). `description_html` ya es campo
calculado (`_get_desc`). El cargador del puerto no tiene
`load_module_graph`: el ciclo de instalación corre por migraciones de
Django (`src/modules/loading.py`), así que `_check` queda sin llamador en
el puerto; se porta igual, por el contrato del modelo.

`base.module.uninstall` no está portado
(`addons/base_import_module/models/__init__.py:44-45` lo registra como
bloqueo). `button_uninstall_wizard` devuelve la acción de la fuente tal
cual: abrirla exige ese asistente, que es otra unidad.

## Pruebas (RED)

`tests/unit/base/test_ir_module_check_and_wizard.py`:

- `_check` avisa por cada módulo sin descripción y calla con descripción;
- `button_uninstall_wizard` devuelve la acción con los ids y exige
  administrador.

## Medido al implementar

**`_check` casi nunca avisa, en la fuente tampoco.** `_get_desc`
(`odoo19c: ir_module.py:175-210`) deja `description_html = False` sólo sin
`name` (`:185-187`); una descripción vacía pasa por `publish_string` y sale
como `<div class="document">…</div>` (`:194-210`). Medido en el puerto:
`description=''` da `Markup('<div class="document">\n\n\n\n</div>\n\n')`. La
primera versión de la prueba suponía que un módulo sin descripción avisaba;
se corrigió a la conducta de la fuente: avisa el módulo sin nombre, calla el
módulo con nombre aunque no tenga descripción.

Prueba: `tests/unit/base/test_ir_module_check_and_wizard.py` (4 casos).

| Anulación | Resultado |
|---|---|
| `_check` mira `description` en vez de `description_html` | 1 failed (`test_check_is_silent_for_a_named_module_without_description`) |
| `button_uninstall_wizard` sin `@assert_log_admin_access` | 1 failed (`test_the_uninstall_wizard_requires_an_administrator`) |
