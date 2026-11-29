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
