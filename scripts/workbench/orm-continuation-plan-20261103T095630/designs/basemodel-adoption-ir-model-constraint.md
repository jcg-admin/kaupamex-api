# Adopción de `BaseModel`: `ir.model.constraint`

Unidad hija `basemodel-adoption-ir-model-constraint-0397` del paraguas
`basemodel-adoption-0397` (`designs/basemodel-adoption-program.md`).
Referencia medida en `odoo-tools@abe4040ec1`.

## Por qué ésta

Es la hermana de `ir.model.relation` (`designs/basemodel-adoption-ir-model-relation.md`),
en el mismo archivo, con la misma forma: un registro de esquema escrito por
debajo del ORM y borrado al desinstalar. A diferencia de aquélla, ésta sí
tiene consumidores de producto: el reflejo de `init_models` y las claves
foráneas del registro.

## Contrato de la referencia

`odoo19c: odoo/addons/base/models/ir_model.py:1850-2003`:
`class IrModelConstraint(models.Model)` con `_name`, `_description`,
`_allow_sudo_commands = False`; campos `name` (`:1859`), `definition`
(`:1862`), `message` (`:1863`), `model` (`:1864`), `module` (`:1865`),
`type` (`:1866`); `_module_name_uniq` (`:1870`).

- `unlink(self)` (`:1873-1924`): `check_access('unlink')`; recorre
  `self.sorted(key='id', reverse=True)`; salta el DDL de un nombre con
  dueños fuera de `self.ids`; suelta restricción (`f`, `u`) o índice (`i`)
  si existe en `pg_constraint`; y cierra con `super().unlink()` sobre el
  recordset entero.
- `copy_data(self, default=None)` (`:1926-1928`): sufijo `_copy`.
- `_reflect_constraint(self, model, conname, type, definition, module,
  message=None)` (`:1930-1976`): devuelve `self.browse(id)` si crea o
  modifica, `None` si la fila ya decía lo mismo.
- `_reflect_constraints(self, model_names)` (`:1978-1981`): por nombre,
  `self._reflect_model(self.env[model_name])`.
- `_reflect_model(self, model)` (`:1983-2003`): refleja cada objeto de
  tabla y registra su identificador externo `<módulo>.constraint_<nombre>`
  con `ir.model.data._update_xmlids` si el registro cambió, o
  `_load_xmlid` si no.

Consumidores en la referencia:

- `odoo19c: odoo/orm/registry.py:741,757`: `init_models` abre
  `env = Environment(cr, SUPERUSER_ID, context)` y llama
  `env['ir.model.constraint']._reflect_constraints(model_names)`.
- `odoo19c: odoo/orm/registry.py:938,943`: `check_foreign_keys` llama
  `model.env['ir.model.constraint']._reflect_constraint(model, conname,
  'f', None, module)`.
- `odoo19c: odoo/addons/base/models/ir_model.py:2591`: el paso de
  desinstalación de `ir.model.data` borra
  `self.env['ir.model.constraint'].browse(...)`.

## Estado del puerto, medido

`src/addons/base/models/ir_model.py`: `IrModelConstraint(models.CopyMixin,
TimeStampedModel)`. `_reflect_constraint`, `_reflect_constraints`,
`_reflect_model` y `_module_data_uninstall` son `classmethod` con `using`.
`_reflect_constraints` recibe clases, no nombres. `_reflect_model` no
registra el identificador externo. `unlink` no existe: su cuerpo vive en
`_module_data_uninstall(modules_to_remove)`, que borra sólo las filas
propias. Consumidores: `src/orm/registry.py` (`_reflect_all` y
`_reflect_foreign_key`, por la clase de `self.models`), y las pruebas
`tests/integration/base/test_ir_model_reflect_write_path.py` y
`tests/integration/base/test_ir_model_reflect_selection.py`.

## Lo que esta unidad hace

1. `IrModelConstraint(models.BaseModel, TimeStampedModel)`.
2. `unlink(self)` con el cuerpo de la fuente: `check_access('unlink')`,
   guarda de propiedad por nombre y `super().unlink()` del recordset
   entero. El `ALTER TABLE ... DROP CONSTRAINT` y el `DROP INDEX` siguen
   siendo la divergencia de mecanismo ya declarada (el esquema lo gobiernan
   las migraciones); se registran en el log. `_module_data_uninstall`
   desaparece.
3. `_reflect_constraint` como método de instancia, con el `INSERT ...
   RETURNING` y el `UPDATE` de la fuente; devuelve `self.browse(id)` o
   `None`. El `message` sigue siendo texto (eje de traducción: #184).
4. `_reflect_constraints(self, model_names)` por nombre, y
   `_reflect_model(self, model)` con el registro de
   `<módulo>.constraint_<nombre>`.
5. El registro llama a los dos a través de un entorno, como la fuente:
   `_reflect_all` y `_reflect_foreign_key` abren
   `Environment(using, SUPERUSER_ID, context)`.

Prueba de la unidad: `tests/unit/base/test_ir_model_constraint_basemodel.py`.
Prueba del paraguas: `tests/unit/orm/test_basemodel_reach.py`.

## Lo que esta unidad no cierra

- El paso de desinstalación de `ir.model.data` que invoca este `unlink`
  (`odoo19c: ir_model.py:2591`) es la unidad
  `ir-model-data-uninstall-steps-0397`, ya registrada.
