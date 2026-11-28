# `parent_id` y `child_ids` de `ir.module.category`, y `_update_category`

Sucesora de `designs/ir-module-update-dependencies-exclusions.md`.
TASK-API-0397. Referencia medida en `odoo-tools@abe4040ec1`.

## Contrato medido en la referencia

`odoo19c: odoo/addons/base/models/ir_module.py`:

- `:83` `parent_id = fields.Many2one('ir.module.category', string='Parent Application', index=True)`.
- `:84` `child_ids = fields.One2many('ir.module.category', 'parent_id', string='Child Applications')`.
- `:862-877` `_update_category(category='Uncategorized')`:
  1. Recorre `category_id` hacia arriba por `parent_id` y arma la ruta actual.
  2. Si detecta un ciclo, corta el enlace con `current_category.parent_id = False`
     y avisa por el log.
  3. Si la ruta del manifest difiere de la actual, llama a
     `modules.db.create_categories(self.env.cr, categs)` y escribe
     `category_id`.

## Estado del puerto, medido

- El campo se llama `parent` (`ir_module.py:92-96`, `related_name='child'`), y
  su columna ya es `parent_id`. Su docstring declara el renombre
  (`parent_id → parent`, `:74`). `scripts/fk_naming_baseline.txt:582` lo
  congela como deuda de forma C.
- `_update_category` no existe. `_update_category` lee `parent_id` como
  registro, y en el puerto `parent_id` es el attname entero. Portar verbatim
  exige el nombre de la fuente.
- Consumidores de `parent` en `ir.module.category`, por `grep`:
  - `modules/db.py:176` (`get_field('parent')`);
  - `_check_parent_not_circular` (`ir_module.py:159,165`);
  - `tests/integration/base/test_ir_actions_constraints.py:228,235,236,244`;
  - `tests/integration/base/test_module_catalog_database.py:207`;
  - `tests/integration/base/test_module_category_tree.py:148`;
  - `tests/unit/modules/test_module_category_migration.py:97`;
  - `tests/unit/orm/test_one2many.py:99,100,130,271,272,279`.

  Los `'parent'` de `test_orm.category` son otro modelo y no cambian.
- `create_categories(cr, categories)` lee `cr.db.alias`
  (`modules/db.py:170`): espera un cursor de Django. `env.cr` es la conexión
  (`orm/environments.py:1110-1115`).

## Lo que esta unidad hace

1. Renombra `parent` → `parent_id` con `db_column='parent_id'` y
   `related_name='+'`, y declara `child_ids` como `One2many('ir.module.category', 'parent_id')`.
   Es la misma forma que `ir-module-dependency-module-id`. La migración sólo
   cambia el estado (`RenameField` + `AlterField`): la columna no cambia.
2. Lleva los consumidores al nombre nuevo. `modules/db.py` pasa a
   `get_field('parent_id')`.
3. Porta `_update_category` con el cuerpo de la fuente. La llamada a
   `create_categories` le pasa un cursor de la conexión de `env.cr`
   (`with self.env.cr.cursor() as cr`), que es el receptor que la función del
   puerto espera.
4. Retira la línea 582 del baseline de forma C.

## Pruebas (RED)

`tests/unit/base/test_ir_module_category_parent_id.py`:

- `IrModuleCategory._meta.get_field('parent_id').column == 'parent_id'`, y
  `child_ids` devuelve las hijas.
- `_update_category('Sales/Sub')` crea la ruta y escribe `category_id` en la
  hoja. Una segunda llamada con la misma ruta no escribe nada.
- Un ciclo persistido por SQL en la ruta actual se corta
  (`parent_id = False`) y avisa por el log.

## Medido

| Símbolo | Cambio |
|---|---|
| `IrModuleCategory.parent_id` | renombre de `parent`, columna igual |
| `IrModuleCategory.child_ids` | nuevo |
| `IrModuleCategory._check_parent_not_circular` | lee `parent_id` |
| `IrModule._update_category` | nuevo |
| `create_categories` | `get_field('parent_id')` |
| `0158_ir_module_category_parent_id` | migración de estado |

## Anulaciones, medidas

Sobre `tests/unit/base/test_ir_module_category_parent_id.py` (4 casos), con
`annul-categ.py`. La restauración, comprobada con `cmp`, dio `True`.

| Retirado | Caso que cae |
|---|---|
| aviso del ciclo cortado | `test_update_category_cuts_a_persisted_loop` |
| comparación de ruta (`if True`) | `test_update_category_with_the_same_path_does_not_write` |
| `child_ids` | `test_parent_id_keeps_the_column_and_child_ids_reads_children` |

El corte del ciclo (`parent_id = False`) no se anula por separado: sin él, el
recorrido no termina. Su efecto lo mide el mismo caso del aviso.

Consumidores de `parent_id` en `modules/db.py`: con el campo renombrado,
`parent_id` nombra el registro y `parent_id_id` el entero. Por eso
`create_categories` compara `category.parent_id_id` y construye con
`parent_id_id=`.

## Medido, con fuente

| Símbolo | Archivo | Fuente |
|---|---|---|
| `IrModuleCategory.parent_id` (renombre de `parent`, `db_column='parent_id'`) | `src/addons/base/models/ir_module.py` | `odoo19c: odoo/addons/base/models/ir_module.py:83` |
| `IrModuleCategory.child_ids` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:84` |
| `IrModuleCategory._check_parent_not_circular` lee `parent_id` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:101` |
| `IrModule._update_category` | ídem | `odoo19c: odoo/addons/base/models/ir_module.py:862-877` |
| `create_categories` lee `parent_id`/`parent_id_id` | `src/modules/db.py` | `odoo19c: odoo/modules/db.py:127` |
| migración `0158_ir_module_category_parent_id`: `RenameField` + `AlterField` de estado | `src/addons/base/migrations/0158_ir_module_category_parent_id.py` | `odoo19c: odoo/addons/base/models/ir_module.py:83` |

Prueba: `tests/unit/base/test_ir_module_category_parent_id.py`.
