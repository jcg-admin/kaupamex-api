# Adopción de `BaseModel`: `ir.sequence` e `ir.sequence.date_range`

Unidad hija `basemodel-adoption-ir-sequence-0397` del paraguas
`basemodel-adoption-0397` (`designs/basemodel-adoption-program.md`).
Referencia medida en `odoo-tools@abe4040ec1`.

## Por qué juntas

`ir.sequence.date_range` apunta a `ir.sequence` (`sequence_id`) y la
secuencia lleva su `One2many` `date_range_ids`; cada una llama a la otra
(`_create_date_range_seq`, `_next`, `get_next_char`). El paraguas fija el
grupo por las referencias entre modelos, no por el addon.

## Contrato de la referencia

`odoo19c: odoo/addons/base/models/ir_sequence.py:85-294` (`IrSequence`) y
`:295-376` (`IrSequenceDate_Range`).

`IrSequence`: `_order = 'name, id'`, `_allow_sudo_commands = False`.

- `number_next_actual`: calculado con `inverse`
  (`_get_number_next_actual` `:98`, `_set_number_next_actual` `:110`).
- `create` (`:155-163`): tras `super().create`, crea `ir_sequence_%03d`
  para cada secuencia `standard`.
- `unlink` (`:165-167`): suelta las secuencias nativas y llama a
  `super().unlink()`.
- `write` (`:169-198`): los cuatro casos por implementación previa y
  nueva. Con la implementación sin cambio, altera `number_next` sólo si
  `vals.get('number_next')` (`:179-180`) y el incremento sólo si cambió, y
  en ese caso también el de cada `date_range_ids._alter_sequence`
  (`:181-183`). Cierra con `self.flush_model(vals.keys())`.
- `next_by_id` (`:273-276`) y `next_by_code` (`:278-292`): `check_access('read')`
  sobre `self.browse()`; `next_by_code` elige por `self.env.company`.

`IrSequenceDate_Range`: `_rec_name = "sequence_id"`,
`_allow_sudo_commands = False`, `_unique_range_per_sequence`.

- `number_next_actual` calculado con `inverse` (`:306`, `:316`);
  `default_get` (`:321`); `_next` (`:336`).
- `_alter_sequence` (`:343`), privado.
- `create` (`:348-356`), `unlink` (`:358-360`) y `write` (`:362-376`): crean,
  sueltan y alteran `ir_sequence_%03d_%03d`.

Consumidores de `next_by_code` en la referencia: la empresa llega por el
entorno, con `self.env['ir.sequence'].with_company(...)` o la del propio
entorno (`account/models/account_payment.py:420`,
`purchase/models/purchase_order.py:404`,
`purchase_requisition/models/purchase_requisition.py:92,94,110`,
`stock/models/stock_package_type.py:131`, `stock/models/stock_scrap.py:155`).
Los altas de secuencias de la referencia son `self.env['ir.sequence'].create`.

## Estado del puerto, medido

`src/addons/base/models/ir_sequence.py`: `IrSequence(TimeStampedModel)` e
`IrSequenceDateRange(models.DefaultGetMixin, TimeStampedModel)`.

- Los cuerpos de `create`/`write`/`unlink` viven en `save` y `delete`
  (`:282`, `:337`, `:625`, `:643`).
- Medido en `src/orm/models.py`: `BaseModel.create` y `BaseModel.write`
  terminan en `save()`, pero `BaseModel.unlink` borra con
  `QuerySet.delete()`, que no llama al `delete()` del modelo. Tras la
  adopción, borrar por el recordset dejaría vivas las secuencias nativas.
- El `save` de `IrSequence` diverge de `write` en dos puntos: altera
  `number_next` siempre que el valor cambia (la fuente, sólo si
  `vals.get('number_next')`), y vuelve a alterar el incremento de cada
  subsecuencia en toda escritura (el bucle queda fuera de la comprobación
  del incremento; la fuente lo hace sólo si cambió).
- `number_next_actual` es una `property` de Python.
- `next_by_code` es `classmethod` con un parámetro `company` que la fuente
  no tiene; devuelve `None` en vez de `False` (decisión declarada,
  H-API-590, que esta unidad conserva).
- `alter_sequence` publica el `_alter_sequence` privado de la fuente.
- Consumidores: cinco altas por `IrSequence.objects.create` en producto
  (`addons/account_check_printing/models/account_journal.py:164`,
  `addons/purchase/models/purchase_order.py:109`,
  `addons/sale/models/sale_order.py:58`,
  `addons/stock/models/stock_package_type.py:329,361`), cuatro llamadas a
  `next_by_code` con `company=` (`account_payment.py:192`,
  `purchase_order.py:112`, `purchase_requisition.py:412`,
  `stock_scrap.py:525`) y una sin empresa (`stock_package_type.py:430`);
  35 altas por `objects.create` en 10 archivos de prueba.

## Lo que esta unidad hace

1. Las dos clases heredan `(models.BaseModel, TimeStampedModel)`.
2. `create`, `write` y `unlink` de las dos clases con los cuerpos de la
   fuente; `save` y `delete` desaparecen. Las dos divergencias de `write`
   se corrigen.
3. `number_next_actual` como campo calculado no almacenado con `inverse`,
   en las dos clases.
4. `next_by_id` y `next_by_code` con `check_access('read')`;
   `next_by_code` sin `company`, con la empresa del entorno.
5. `_alter_sequence` vuelve a ser privado.
6. Los consumidores pasan a `self.env['ir.sequence']`: altas con `create`
   y empresa con `with_company`.

Prueba de la unidad: `tests/unit/base/test_ir_sequence_basemodel.py`.
Prueba del paraguas: `tests/unit/orm/test_basemodel_reach.py`.

## Medido al implementar

- **Prosa heredada corregida: el paso cero.** El `save` del puerto y el
  caso `test_a_zero_step_is_refused` sostenían que la fuente crea con
  `vals.get('number_increment', 1)` y rechaza un paso cero al crear. En Odoo
  19 `create` pasa `seq.number_increment or 1`
  (`odoo19c: odoo/addons/base/models/ir_sequence.py:162`): el paso cero se
  acepta y la secuencia nativa avanza de uno en uno. La guarda *"Step must
  not be zero"* (`:15-16`) sólo se alcanza por los caminos que pasan el
  paso crudo: pasar de `no_gap` a `standard` en `write` (`:189-194`), el
  alta de un rango (`:352-355`) y `_alter_sequence` (`:33-34`). El caso se
  reescribe en dos: el alta lo acepta y el paso a `standard` lo rechaza.
- **`env.company` no leía `with_company`.** `next_by_code` lee
  `self.env.company` y sus llamadores fijan la empresa con `with_company`;
  el entorno del puerto ignoraba `allowed_company_ids`. Se cerró antes como
  unidad propia: `environment-companies-from-context-0485`
  (`designs/environment-companies-from-context.md`).
- **El orden por la empresa.** `order='company_id'` (`:287`) resuelve el
  `_order` de `res.company` (`'sequence, name'`), cuyo `name` llega por
  delegación y el orden del puerto aún no sigue. Con el dominio acotado a
  la empresa y a las globales, un orden estable que pone primero la de la
  empresa da el mismo primer elemento. Sucesor:
  `order-by-delegated-comodel-field-0397`.
- **El default de un campo no almacenado al crear.** El alta del rango lee
  `seq.number_next_actual or 1` (`:355`), que en la fuente es el valor que
  `default_get` fija (`:320-325`) y el `inverse` acaba de escribir. El
  `_add_missing_default_values` del puerto sólo pide default a los campos
  concretos de Django (`_field_names`, `src/orm/models.py`), así que leer
  el calculado consultaría una secuencia que aún no existe; se lee
  `number_next`, el mismo número. Sucesor:
  `add-missing-defaults-nonstored-0397`.
- **`company_id` sin default.** La fuente declara
  `default=lambda s: s.env.company` (`:150-151`); el puerto deja la empresa
  vacía. Cambiarlo hace de toda secuencia sin empresa explícita una
  secuencia de la empresa activa, y afecta a cada siembra del árbol. Sucesor:
  `ir-sequence-company-default-0397`.
- `create` es `classmethod`, la convención de los `BaseModel` del árbol
  (`src/addons/base/models/ir_actions.py`).
- La clave `sequence` del rango pasa a `related_name='+'` y el lado
  `One2many` lo declara `date_range_ids`; migración de estado
  `src/addons/base/migrations/0162_irsequencedaterange_sequence_one2many.py`.

## Símbolos

| Símbolo | Archivo | Fuente |
|---|---|---|
| `_update_nogap` | `src/addons/base/models/ir_sequence.py` | `odoo19c: odoo/addons/base/models/ir_sequence.py:57-63` |
| `IrSequence.number_next_actual`, `IrSequence._get_number_next_actual`, `IrSequence._set_number_next_actual` | ídem | `odoo19c: odoo/addons/base/models/ir_sequence.py:98-113,141-144` |
| `IrSequence.date_range_ids` | ídem | `odoo19c: odoo/addons/base/models/ir_sequence.py:153` |
| `IrSequence.create` | ídem | `odoo19c: odoo/addons/base/models/ir_sequence.py:155-163` |
| `IrSequence.unlink` | ídem | `odoo19c: odoo/addons/base/models/ir_sequence.py:165-167` |
| `IrSequence.write` | ídem | `odoo19c: odoo/addons/base/models/ir_sequence.py:169-198` |
| `IrSequence._get_current_sequence` | ídem | `odoo19c: odoo/addons/base/models/ir_sequence.py:114-128` |
| `IrSequence._next_do` | ídem | `odoo19c: odoo/addons/base/models/ir_sequence.py:200-205` |
| `IrSequence._create_date_range_seq` | ídem | `odoo19c: odoo/addons/base/models/ir_sequence.py:244-259` |
| `IrSequence._next` | ídem | `odoo19c: odoo/addons/base/models/ir_sequence.py:261-271` |
| `IrSequence.next_by_id` | ídem | `odoo19c: odoo/addons/base/models/ir_sequence.py:273-276` |
| `IrSequence.next_by_code` | ídem | `odoo19c: odoo/addons/base/models/ir_sequence.py:278-292` |
| `IrSequenceDateRange.number_next_actual`, `IrSequenceDateRange._get_number_next_actual`, `IrSequenceDateRange._set_number_next_actual` | ídem | `odoo19c: odoo/addons/base/models/ir_sequence.py:306-318,331-334` |
| `IrSequenceDateRange.default_get` | ídem | `odoo19c: odoo/addons/base/models/ir_sequence.py:320-325` |
| `IrSequenceDateRange._next` | ídem | `odoo19c: odoo/addons/base/models/ir_sequence.py:336-341` |
| `IrSequenceDateRange._alter_sequence` | ídem | `odoo19c: odoo/addons/base/models/ir_sequence.py:343-346` |
| `IrSequenceDateRange.create` | ídem | `odoo19c: odoo/addons/base/models/ir_sequence.py:348-356` |
| `IrSequenceDateRange.unlink` | ídem | `odoo19c: odoo/addons/base/models/ir_sequence.py:358-360` |
| `IrSequenceDateRange.write` | ídem | `odoo19c: odoo/addons/base/models/ir_sequence.py:362-376` |

Prueba: `tests/unit/base/test_ir_sequence_basemodel.py`.

## Consumidores

Con `ir.sequence` en `BaseModel`, la creación por `objects.create` ya no pasa
por `IrSequence.create` (`odoo19c: odoo/addons/base/models/ir_sequence.py:155-163`),
que es quien crea la secuencia nativa; y `next_by_code` es un método de
recordset (`@api.model`), no de clase. Cada consumidor vuelve a la forma de su
fuente: `env['ir.sequence']`, con `sudo()` donde la fuente lo pone y
`with_company()` donde la fuente fija la empresa.

| Símbolo | Archivo | Fuente | Prueba |
|---|---|---|---|
| `CheckPrintingJournalSettings.ensure_check_sequence` | `addons/account_check_printing/models/account_journal.py` | `odoo19c: addons/account_check_printing/models/account_journal.py:85-94` | `tests/unit/account_check_printing/test_account_journal_check_printing.py` |
| `CheckPrintingJournalSettings.set_next_check_number` | ídem | `odoo19c: addons/account_check_printing/models/account_journal.py:57-77` | ídem |
| `CheckPrintingPaymentInfo.set_check_number` | `addons/account_check_printing/models/account_payment.py` | `odoo19c: addons/account_check_printing/models/account_payment.py:115-119` | `tests/unit/account_check_printing/test_account_payment_check_printing.py` |
| `_next_purchase_name` | `addons/purchase/models/purchase_order.py` | `odoo19c: addons/purchase/models/purchase_order.py:404` | `tests/unit/purchase/test_purchase_order_sequence.py` |
| `PurchaseRequisition._next_name` | `addons/purchase_requisition/models/purchase_requisition.py` | `odoo19c: addons/purchase_requisition/models/purchase_requisition.py:92,94,110` | `tests/unit/purchase_requisition/test_purchase_requisition_basemodel.py` |
| `_create_scrap_sequence` | `addons/stock/models/res_company.py` | `odoo19c: addons/stock/models/res_company.py:99-113` | `tests/unit/stock/test_stock_location_warehouse.py` |
| `StockWarehouseOrderpoint._next_name` | `addons/stock/models/stock_orderpoint.py` | `odoo19c: addons/stock/models/stock_orderpoint.py:28-30` | `tests/integration/stock/test_stock_orderpoint.py` |
| `StockPackageType._get_next_name_by_sequence` | `addons/stock/models/stock_package_type.py` | `odoo19c: addons/stock/models/stock_package_type.py:129-131` | `tests/integration/sale/test_stock_product_surface.py` |
| `StockPackageType.apply_sequence_code` | ídem | `odoo19c: addons/stock/models/stock_package_type.py:94-127` | ídem |
| `StockWarehouse._create_or_update_sequences_and_picking_types` | `addons/stock/models/stock_warehouse.py` | `odoo19c: addons/stock/models/stock_warehouse.py:351-388` (`IrSequenceSudo = self.env['ir.sequence'].sudo()`, :359) | `tests/unit/stock/test_stock_location_warehouse.py` |
| `StockPickingType.create` | `addons/stock/models/stock_picking.py` | `odoo19c: addons/stock/models/stock_picking.py:159-175` | `tests/unit/stock/test_stock_picking.py` |
| `StockScrap.do_scrap`, `AccountPayment` (nombre del pago), `_next_sale_name`, `StockPicking.create`/`write` | `addons/stock/models/stock_scrap.py`, `addons/account/models/account_payment.py`, `addons/sale/models/sale_order.py`, `addons/stock/models/stock_picking.py` | `odoo19c: addons/stock/models/stock_scrap.py:155`, `addons/account/models/account_payment.py:420`, `addons/sale/models/sale_order.py:1010`, `addons/stock/models/stock_picking.py:1121-1124,1143-1146` | `tests/unit/stock/test_stock_picking.py`, `tests/unit/account/test_payment_date_name.py` |

Las migraciones de datos (`addons/account/data/sequences.py`,
`addons/account_check_printing/data/check_payment_method.py`) siguen con el
modelo histórico de `apps.get_model`: allí no existe `env`, y la primera ya
crea la secuencia nativa por su cuenta; la segunda es `no_gap`, sin secuencia
nativa.
