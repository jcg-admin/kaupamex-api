# `unlink` retira las referencias sin clave foránea

Unidad `unlink-dangling-references-0397` (TASK-API-0397). Referencia medida
en `odoo-tools@abe4040ec1`.

## Contrato de la referencia

`odoo19c: odoo/orm/models.py`, `BaseModel.unlink`:

| Paso | Líneas |
|---|---|
| `Data`, `Defaults`, `Attachment` con `sudo()` y sin contexto | `:4221-4225` |
| por cada lote de `cr.IN_MAX`: `DELETE`, luego `ir.model.data` con `model = self._name` y `res_id` del lote | `:4232-4248` |
| `ir_attachment` con `res_model`/`res_id` del lote, leído por SQL | `:4250-4258` |
| `ir.default` como respaldo de un Many2one dependiente de empresa: `UserError` salvo `MODULE_UNINSTALL_FLAG` | `:4260-4270` |
| Many2one dependiente de empresa en jsonb: `restrict` → `UserError`, si no `SET NULL` dentro del jsonb | `:4272-4315` |
| `Defaults.discard_records(records)` | `:4317-4319` |
| `invalidate_all(flush=False)`, luego `unlink` de lo acumulado en `ir.model.data` e `ir.attachment` | `:4321-4327` |
| registro de auditoría `_unlink.info` | `:4329-4330` |

Comentario de la fuente, verbatim: *"these are not connected with real
database foreign keys, and would be dangling references"*.

## Estado del puerto, medido

`src/orm/models.py:9214-9263`: ACL, `@api.ondelete`, cómputos pendientes,
`flush_all`, `modified(before=True)`, `QuerySet.delete` e
`invalidate_all`. **No** retira `ir.model.data`, `ir.attachment` ni
`ir.default`, y no registra la auditoría. Su docstring afirma que la
limpieza «sigue en manos de sus propios receptores de borrado»: medido, no
existe ningún receptor `post_delete` que retire `ir.model.data` de otro
modelo (el único sin `sender` es `orm.invalidate_after_django_delete`,
`src/orm/models.py:11913`, que sólo invalida la caché). La prosa es falsa.

## Por qué aparece ahora

Desde `df150d69`, `update_list` crea las filas con `IrModule.create`, que
escribe `base.module_<nombre>` (`odoo19c: ir_module.py:771-783`). La prueba
que vacía el catálogo (`tests/conftest.py::empty_module_catalog`) dejaba
esos identificadores sin dueño, y el catálogo siguiente chocaba con
`ir_model_data_module_name_uniq` (gate F2 de `b557aaba`). La fixture los
retira mientras esta unidad no se integre.

## Lo que esta unidad hará

1. Portar los pasos `:4221-4330` en `BaseModel.unlink`, en lotes, con el
   mismo orden.
2. Corregir la prosa del docstring.
3. Retirar de `empty_module_catalog` el borrado explícito de
   `ir.model.data` y hacer que vacíe el catálogo con `unlink`.

Pruebas (RED): borrar un registro con identificador externo deja la fila
de `ir.model.data` retirada; un adjunto con `res_model`/`res_id` del
registro se retira; con `MODULE_UNINSTALL_FLAG` el respaldo de `ir.default`
no impide el borrado y sin él sí; un `res_id` de otro modelo no se toca
(control del filtro por modelo).
