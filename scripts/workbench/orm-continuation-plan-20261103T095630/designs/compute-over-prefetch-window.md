# El cómputo sin columna se calcula sobre la ventana de prelectura

Unidad `compute-over-prefetch-window-0397` (TASK-API-0397). Referencia
medida en `odoo-tools@abe4040ec1`. Destapada al portar
`designs/ir-module-dependency-computed-fields.md`.

## Contrato de la referencia

`odoo19c: odoo/orm/fields.py`, rama de fallo de caché de `Field.__get__`
para un campo calculado sin columna (o fila nueva sin origen):

| Paso | Líneas |
|---|---|
| fila protegida → valor nulo | `:1737-1739` |
| `recs = record if self.recursive else self._to_prefetch(record)` | `:1741` |
| `compute_value(recs)`; ante `AccessError`/`MissingError`, `compute_value(record)` | `:1742-1748` |
| todo id del lote sin valor: `ValueError` si `readonly` y sin columna, si no el nulo | `:1750-1757` |
| la caché se vuelve a pedir: el cómputo pudo invalidarla entera | `:1759-1762` |

`_to_prefetch` devuelve `record.browse(...)` (`:1588-1593`), un recordset.

Consecuencia: un cuerpo de cómputo recibe el lote y **itera**
(`for record in self`). Es la forma de todos los cuerpos de la fuente.

## Estado del puerto, medido

- `_to_prefetch`: devuelve un recordset a un recordset de `BaseModel`
  desde `00626917` (antes, un `QuerySet`); sin otro consumidor.
- `FieldDescriptor.__get__`, rama `compute` (`src/orm/fields.py`): calcula
  sobre la fila pedida, con la divergencia declarada en el comentario.

Medido con la rama ya calculando sobre el lote (gate f2-00626917,
`--maxfail=1`, se detuvo a los dos):

| Caso | Causa |
|---|---|
| `tests/unit/base/test_ir_fields_relational.py::TestTheNameSubfield::test_several_matches_warn_without_failing` | `BaseModel._compute_display_name` (`src/orm/models.py:4790`) lee `getattr(self, rec_name)` sobre el lote: `Expected singleton: res.country(a, b)` |
| `tests/unit/account/test_account_account_code_compute.py::test_the_code_is_read_at_the_root_of_the_active_company` | el cómputo de `code` de `account.account` no asigna a cada registro del lote: `False` en vez de `'101000'` |

Son una cota inferior: el gate se detuvo en el primer fallo de cada
trabajador.

## Lo que esta unidad hará

1. Medir el radio completo: la suite sin `--maxfail` con la rama sobre el
   lote, y listar cada cuerpo que no itera.
2. Llevar cada uno a la forma de la fuente (`for record in self`), citando
   su contraparte.
3. Activar la rama `:1741-1757` en `__get__` y retirar la divergencia.

Prueba (RED), ya escrita una vez y retirada de la unidad de dependencias:
leer `depend_id` sobre dos aristas invoca `_compute_depend` una sola vez con
las dos (`calls == [2]`). Anulaciones medidas entonces, cada una cae sólo ese
caso: la rama sobre la fila sola; `_to_prefetch` devolviendo `QuerySet`.
