# Adopción de BaseModel en `ir.model.access`: la clase, su escritura y sus nombres

Unidad `basemodel-adoption-ir-model-access-0397` (TASK-API-0397). Fuente:
`odoo19c: odoo/addons/base/models/ir_model.py:2072-2222`
(`odoo-tools@abe4040ec1`). Puerto: `class IrModelAccess` en
`src/addons/base/models/ir_model.py`. Escrito 2026-11-30T17:52:27, antes de
tocar código. Censo de partida: `research-ir-model-access.md` del scratchpad
de la sesión.

`ir.model.access` es la primera mitad de la resolución de permiso:
`AccessQuerySet._check_access` llama a `check` para cada modelo antes de mirar
las reglas. La unidad cambia la clase, su escritura y los nombres de los
parámetros, y deja la consulta del permiso como está.

## Contrato de la fuente (los símbolos de esta unidad)

| Símbolo | Fuente | Contrato |
|---|---|---|
| clase | `:2072` | `models.Model` de la fuente, o sea `BaseModel` aquí |
| `_get_allowed_models` | `:2135-2155` | parámetro `mode`; `flush_model()` antes de la consulta |
| `check` | `:2157-2173` | `@api.model`, parámetros `model, mode='read', raise_exception=True` |
| `_make_access_error` | `:2175-2194` | parámetros `model, mode` |
| `call_cache_clearing_methods` | `:2196-2199` | `env.invalidate_all()` y `clear_cache('stable')` |
| `create` | `:2204-2214` | `@api.model_create_multi`; vacía antes; avisa una vez por permiso sin grupo |
| `write` | `:2216-2218` | vacía antes y escribe |
| `unlink` | `:2220-2222` | vacía antes y borra |

## Medido en el puerto

- `IrModelAccess(TimeStampedModel)`, sin `BaseModel`.
- `check`, `_get_allowed_models` y `_make_access_error` llaman `access_mode` al
  parámetro que la fuente llama `mode`. `ir_actions.py:425` llama
  `check(res_model, mode='read', raise_exception=False)`: `mode` cae en
  `**django_checks` y **se descarta en silencio**. Acierta sólo porque
  `'read'` es el valor por defecto; con otro modo pediría lectura.
- `group_names_with_access` y `_get_access_groups` sí usan `access_mode`, como
  la fuente.
- No existen `create`, `write` ni `unlink`; `save()` y `delete()` vacían la
  caché antes de escribir. Un borrado en masa (`QuerySet.delete()`) no vacía
  nada.
- `call_cache_clearing_methods` no llama `invalidate_all()`;
  `_get_allowed_models` no vuelca el modelo antes de consultar.
- ACL igual a la fuente (`security/ir_model_access.py:144-148`).

## Diseño

1. `class IrModelAccess(models.BaseModel, TimeStampedModel)`. `check` sigue
   siendo `classmethod`: despacha por la firma entre la resolución de permiso
   y el `check` de *system checks* de Django, que comparten nombre.
2. `check(cls, model=None, mode='read', raise_exception=True, user=None,
   **django_checks)`, `_get_allowed_models(cls, mode='read', user=None)` y
   `_make_access_error(cls, model, mode)`: el nombre de la fuente. Con eso el
   `mode='write'` de un llamador llega.
3. `create` (`@api.model_create_multi` de clase), `write` y `unlink` con el
   cuerpo de la fuente: `call_cache_clearing_methods()` antes; `create` avisa
   del permiso sin grupo. `save()` deja de avisar cuando la escritura viene de
   `create`, para no avisar dos veces, y sigue avisando en la puerta de Django.
4. `call_cache_clearing_methods` añade `self.env.invalidate_all()`.
5. `_get_allowed_models` vuelca el modelo (`flush_model`) antes de consultar.
6. Una señal `post_delete` vacía la caché en el borrado en masa, como
   `ir.rule` (`_clear_caches_after_unlink`): el receptor
   `_clear_access_caches_after_unlink` vacía la familia `stable` del registro
   de la base de la fila.
7. La migración es sólo de estado, como `0144_ir_embedded_actions_basemodel`.

## Fuera de esta unidad, con sucesor

- La clave de caché de la fuente (`self.env.uid`, `mode`, familia por defecto)
  en lugar de la del puerto (conjunto de grupos, familia `stable`), y
  `_get_allowed_models` sin `user`: van con la resolución de permiso desde el
  entorno. Sucesor: `ir-model-access-allowed-models-from-env-0397`.
- `group_names_with_access` con el SQL de la fuente (idioma y privilegio).
  Sucesor: `ir-model-access-group-names-sql-0397`.

## Pruebas

Nuevo `tests/unit/base/test_ir_model_access_basemodel.py`:

- `check(model, mode='write')` responde por la escritura: un usuario con
  lectura y sin escritura recibe `False`.
- `env['ir.model.access'].sudo().create`, `write` y `unlink` vacían el
  permiso memorizado: `_get_allowed_models` ve el cambio.
- `IrModelAccess.objects.filter(...).delete()` también lo vacía.
- `create` avisa una vez por permiso sin grupo.

Controles de anulación:

- devolver el parámetro a `access_mode` hace caer la aserción de `mode='write'`;
- retirar la señal `post_delete` hace caer la del borrado en masa;
- retirar el aviso de `create` hace caer la del aviso único.

Subconjunto derivado: la sección de pruebas de `research-ir-model-access.md`.
