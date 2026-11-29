# Adopción de `BaseModel`: `ir.model.relation`

Unidad hija `basemodel-adoption-ir-model-relation-0397` del paraguas
`basemodel-adoption-0397` (`designs/basemodel-adoption-program.md`).
Referencia medida en `odoo-tools@abe4040ec1`.

## Por qué ésta

Tras `ir.profile` (6 archivos), el siguiente por archivos que nombran la
clase es `IrModelRelation` (7). Sus dos Many2one apuntan a `ir.model`
(modelo de Django) y a `ir.module.module` (ya `BaseModel`): ejercita el
Many2one desde un `BaseModel` hacia un modelo de Django, ya construido
(`new()` con Many2one hacia un modelo de Django).

## Contrato de la referencia

`odoo19c: odoo/addons/base/models/ir_model.py:2006-2069`:
`class IrModelRelation(models.Model)` con `_name`, `_description`,
`_allow_sudo_commands = False`; campos `name` (`:2015`), `model`
(`:2017`), `module` (`:2018`), `write_date`/`create_date` (`:2019-2020`).

- `_module_data_uninstall(self)` (`:2022-2049`): opera sobre el recordset.
  Exige `self.env.is_system()`; recorre `self.sorted(key='id',
  reverse=True)`; por cada nombre comprueba que todos los dueños están en
  `self.ids`; acumula las tablas existentes; `self.unlink()`; y cierra con
  `DROP TABLE … CASCADE`.
- `_reflect_relation(self, model, table, module)` (`:2051-2069`): método
  de instancia sobre el modelo vacío; `SELECT` de existencia por
  `(name, módulo)` e `INSERT` condicionado.

Consumidores en la referencia:

- `odoo19c: odoo/addons/base/models/ir_model.py:2599-2600`:
  `relations = self.env['ir.model.relation'].search([('module', 'in',
  modules.ids)]); relations._module_data_uninstall()`, dentro de
  `IrModelData._module_data_uninstall`.
- `odoo19c: odoo/orm/fields_relational.py:1334-1336`: `Many2many.update_db`
  difiere `model.env['ir.model.relation']._reflect_relation`.

## Estado del puerto, medido

`src/addons/base/models/ir_model.py:2465-2588`: `IrModelRelation(
TimeStampedModel)`; `_reflect_relation` y `_module_data_uninstall` son
`classmethod` con un `using` explícito. `_module_data_uninstall` recibe la
lista de módulos en lugar de operar sobre el recordset: reconstruye por
`QuerySet` lo que en la fuente es `self`. Sus únicos llamadores son
`tests/integration/base/test_ir_model_relation_reflect.py` y
`tests/integration/base/test_ir_model_reflect_write_path.py`; ningún código
de producto los invoca (los dos consumidores de la referencia faltan, ver
«Lo que esta unidad no cierra»).

## Lo que esta unidad hace

1. `IrModelRelation(models.BaseModel, TimeStampedModel)` con sus atributos
   de clase.
2. `_module_data_uninstall(self)` con el cuerpo de la fuente sobre el
   recordset: guarda `is_system`, `self.sorted(key='id', reverse=True)`,
   comprobación de dueños contra `self.ids`, `self.unlink()`. El
   `DROP TABLE` sigue siendo la divergencia de mecanismo ya declarada
   (`scripts/divergencias_declaradas.txt`): el esquema lo gobiernan las
   migraciones. Devuelve las tablas que la fuente habría soltado.
3. `_reflect_relation(self, model, table, module)` como método de
   instancia; el rechazo con nombre de un módulo o modelo ausente se
   conserva.
4. Las dos pruebas existentes pasan a `env['ir.model.relation']`.

Prueba de la unidad: `tests/unit/base/test_ir_model_relation_basemodel.py`.
Prueba del paraguas: `tests/unit/orm/test_basemodel_reach.py`.

## Lo que esta unidad no cierra

- `IrModelData._module_data_uninstall` del puerto no invoca la limpieza de
  restricciones, campos, selecciones, relaciones ni modelos
  (`odoo19c: ir_model.py:2585-2603`). Sucesor:
  `ir-model-data-uninstall-steps-0397`.
- `Many2many.update_db` no refleja la tabla intermedia
  (`odoo19c: fields_relational.py:1334-1336`). Sucesor:
  `many2many-reflect-relation-0397`.
