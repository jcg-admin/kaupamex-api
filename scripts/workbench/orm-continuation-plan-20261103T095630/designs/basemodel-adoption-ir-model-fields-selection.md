# `ir.model.fields.selection` sobre `BaseModel`

Unidad hija `basemodel-adoption-ir-model-fields-selection-0397` del
paraguas `basemodel-adoption-0397` (TASK-API-0397), con la forma de
`basemodel-adoption-ir-model-constraint.md`: un registro de esquema que el
registro refleja a través del entorno.

## Contrato medido en la referencia

`odoo19c: odoo/addons/base/models/ir_model.py:1507-1846`:
`class IrModelFieldsSelection(models.Model)`, `_order = 'sequence, id'`,
`_description = "Fields Selection"`, `_allow_sudo_commands = False`;
campos `field_id`, `value`, `name` (traducible), `sequence`;
`_selection_field_uniq`.

- `_get_selection(self, field_id)`, `_get_selection_data(self, field_id)`
  (`:1525-1538`).
- `_reflect_selections(self, model_names)` (`:1540-1600`): por nombre, a
  través de `self.env[model_name]`; valida que valor y etiqueta sean texto;
  inserta o actualiza las filas que cambian; registra los identificadores
  externos con el `module` del contexto.
- `_update_selection(self, model_name, field_name, selection)`
  (`:1602-1650`) y `_existing_selection_data` (`:1652-1663`).
- `create` (`:1665-1687`): rechaza un campo que no sea `manual`.
- `write` (`:1689-1721`): rechaza a quien no es administrador sobre un campo
  no `manual`; al renombrar `value` de un campo almacenado emite
  `UPDATE "<tabla>" SET "<campo>"=nuevo WHERE "<campo>"=viejo`.
- `_unlink_if_manual` con `@api.ondelete(at_uninstall=False)`
  (`:1723-1731`) y `unlink` (`:1733-1746`): `_process_ondelete`, luego
  `super().unlink()`.
- `_process_ondelete` (`:1748-1821`) y `_get_records` (`:1823-1846`).

Consumidores en la referencia: `odoo19c: odoo/orm/registry.py`
(`init_models` llama `env['ir.model.fields.selection']._reflect_selections
(model_names)`) e `ir.model.fields._get_selection`.

## Estado del puerto, medido

`IrModelFieldsSelection(models.OriginMixin, TimeStampedModel)`. Los cinco
métodos de lectura y reflejo son `classmethod` con `using`;
`_reflect_selections` recibe clases. `create`/`write`/`unlink` viven en
`save`/`delete`. Consumidores: `src/orm/registry.py` (`_reflect_all`),
`IrModelFields._get_selection`, `src/addons/base/models/ir_fields.py`
(lectura por `objects`), la FK de `base_automation`, y las pruebas
`tests/integration/base/test_ir_model_reflect_selection.py`,
`test_ir_model_ondelete.py`, `test_ir_model_reflect_write_path.py`,
`tests/unit/base/test_reflect_selections_callable.py`.

## La prosa heredada, validada

El docstring de `save` dice que el `UPDATE` de la fuente al renombrar un
valor *«recae sobre el esquema vivo, que aquí gobiernan las migraciones»*.
Es falso: es DML sobre las filas, no DDL. Se porta: las filas que guardaban
el valor viejo pasan al nuevo. Lo que sigue siendo divergencia de
mecanismo es la recarga del registro (`_setup_models__`): el de Django se
congela al importar.

## Cambios

1. `IrModelFieldsSelection(models.BaseModel, TimeStampedModel)`.
2. Los métodos de lectura y reflejo son de instancia, por el entorno;
   `_reflect_selections(self, model_names)` por nombre, y el registro lo
   llama a través de `Environment(using, SUPERUSER_ID, context)` como hace
   con `ir.model.constraint`. `IrModelFields._get_selection` lee por el
   entorno.
3. `create` (classmethod, `api.model_create_multi`) con la guarda de campo
   `manual`; `write` con la guarda de administrador y el `UPDATE` de
   renombre; `_unlink_if_manual` con `@api.ondelete(at_uninstall=False)` y
   `unlink` con `_process_ondelete` antes del borrado. `save`/`delete`
   desaparecen.
4. `_update_selection` sigue insertando sin pasar por `create`, como la
   fuente con `query_insert`: el reflejo escribe la selección de campos
   base.

## Pruebas

`tests/unit/base/test_ir_model_fields_selection_basemodel.py`: tipo y
descripción; el registro refleja por nombre a través del entorno; `create`
sobre un campo base levanta; `write` de un no administrador sobre un campo
base levanta; renombrar el valor de un campo almacenado migra las filas;
`unlink` aplica la política de borrado antes de borrar.
