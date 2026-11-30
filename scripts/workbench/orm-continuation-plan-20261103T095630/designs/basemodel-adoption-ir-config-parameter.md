# Adoptar BaseModel en ir.config_parameter

Unidad `basemodel-adoption-ir-config-parameter-0397` (TASK-API-0397).
Fuente: `odoo19c: odoo/addons/base/models/ir_config_parameter.py` (125 líneas).
Puerto: `src/addons/base/models/ir_config_parameter.py`, clase `SystemParameter`.

## Contrato de la fuente (por símbolo)

| Símbolo | Fuente | Contrato |
|---|---|---|
| `_default_parameters` | `:18-25` | dict clave → callable; pertenecer protege contra borrar/renombrar |
| `init` | `:45` | `with_context(prefetch_fields=False)`; por clave `self.sudo().search([('key','=',key)])` y `params.set_param(key, func())` si `force or not params` |
| `get_param` | `:60` | `@api.model`; `self.browse().check_access('read')`; `return self._get_param(key) or default`, `default=False` |
| `_get_param` | `:73` | `@api.model @ormcache('key', cache='stable')`; `flush_model(['key','value'])` y SQL directo |
| `set_param` | `:82` | `@api.model`; `search` + `write`/`unlink`/`create`; devuelve el valor previo o `False` |
| `create` | `:106` | `@api.model_create_multi`; `clear_cache('stable')` y super |
| `write` | `:110` | rechaza renombrar una clave protegida (`self.mapped('key')`); `clear_cache('stable')` |
| `unlink` | `:118` | `clear_cache('stable')` y super |
| `unlink_default_parameters` | `:123` | `@api.ondelete(at_uninstall=False)`; `ValidationError` por clave protegida |

ACL: `access_ir_config_parameter_system` sólo `group_system`
(`odoo19c: odoo/addons/base/security/ir.model.access.csv:118`), ya portada en
`src/addons/base/security/ir_model_access.py:553`. Por eso los consumidores de
la fuente leen con `env['ir.config_parameter'].sudo().get_param(...)`
(p. ej. `base_geolocalize/models/base_geocoder.py:13,34`,
`digest/models/res_users.py:13-14`).

## Medido en el puerto (2026-11-30, recorrido AST de llamadas `SystemParameter.<m>(...)`)

| Método | `addons/` | `src/addons/` | `tests/` |
|---|---|---|---|
| `get_param` | 60 | 9 | 45 |
| `set_param` | 4 | 2 | 71 |
| `seed`/`init` | 0 | 0 | 12 |
| `create` | 0 | 0 | 2 |

- Llamadas con `using=`: **0** fuera del propio archivo.
- `get_param` sin `default`: 72 (29 de producción). La fuente devuelve
  `False`, el puerto `None`. Leídas las 29: sólo dos están cerca de un
  `is None` (`base_geocoder.py:166`, `digest/models/signals.py:67`), y en las
  dos el `is None` mide otra variable; el parámetro se prueba por verdad. El
  cambio a `False` no altera producción. Los tests que afirman `is None`
  se adaptan.
- `env()['ir.config_parameter']` ya aparece en `src/tools/misc.py:256`
  (`hmac`) y `tests/unit/tools/test_hmac_contract.py:32` **sin** `sudo()`.
  La fuente tampoco lo lleva (`odoo19c: odoo/tools/misc.py:1793`): el
  privilegio lo pone quien llama, que pasa `self.env(su=True)` (11 de 15
  llamadas en `odoo19c`, más `env_sudo`). `hmac` se deja como la fuente; lo
  que se mide al implementar es que los llamadores de `hmac`,
  `hash_sign` y `verify_hash_signed` del puerto pasen un entorno `su`
  (`misc.py:2081` ya lo hace; `addons/website/tools.py:222` pasa `env_sudo`).
- La migración `0094_seed_default_parameters.py` escribe sobre el modelo
  histórico y sólo importa el dict; no le afecta la adopción.

## Diseño

1. `class SystemParameter(RecordLoaderMixin, models.BaseModel)`, igual que
   `AccountAnalyticPlan(models.BaseModel, models.RecordLoaderMixin)`.
2. `get_param`, `_get_param`, `set_param`, `init` pasan a métodos de instancia
   (`@api.model`) sin `using`: la base es la de `self.env`.
   - `get_param(self, key, default=False)` con `self.browse().check_access('read')`.
   - `_get_param` con `self.flush_model(['key', 'value'])` y
     `self.env.execute_query(SQL('SELECT value FROM %s WHERE key = %s', SQL.identifier(self._table), key))`.
     Se elimina la nota H-CFG-IMPL-04 («Django no tiene esa restricción»):
     se porta el cuerpo de la fuente.
   - `set_param` con `search`/`write`/`unlink`/`create` y retorno `False`.
   - `init(self, force=False)` con el cuerpo de la fuente; `seed = init`
     se conserva para sus 9 llamadores de test.
3. `create`/`write`/`unlink` de BaseModel con `self.env.registry.clear_cache('stable')`;
   `write` usa `self.mapped('key')`. `unlink_default_parameters` lleva
   `@api.ondelete(at_uninstall=False)`. Se retiran `save`/`delete`; se
   conserva la señal `post_delete` para el `QuerySet.delete()` de Django.
4. `_DEFAULT_PARAMETERS` pasa a `_default_parameters` (nombre de la fuente);
   sus importadores (`__init__.py`, `0094`, `authz_password_policy/data.py`)
   se actualizan.
5. Consumidores de producción (75 llamadas) → `env()['ir.config_parameter'].sudo().get_param(...)` /
   `.set_param(...)`, la forma de la fuente. Tests: el mismo acceso.

## Prosa heredada que se corrige

- La cabecera cita `scratchpad/odoo19x/…` y `odoo18/extracted/…`: rutas
  inexistentes. Pasa a `odoo19c:` con las líneas de arriba.
- «Django no tiene esa restricción, así que se usa el ORM normal»: se retira;
  se porta el SQL de la fuente.
- «`get_param` … `classmethod`»: deja de ser cierto.

## Sucesores (no se cierran en esta unidad; se registran en el plan)

- `ir-config-parameter-class-and-table-0397`: la clase de la fuente es
  `IrConfig_Parameter` y su tabla `ir_config_parameter`; el puerto usa
  `SystemParameter` / `system_parameter` (88 usos de `.objects`, migraciones
  históricas con `apps.get_model('base', 'SystemParameter')`). Necesita
  `RenameModel` + `AlterModelTable`, y se mide su alcance aparte.
- `_key_uniq` como `models.Constraint` en `Meta.constraints` va con la tarea
  de objetos de tabla en curso (`_table_objects`).

## Verificación

- `tests/unit/base/test_system_parameter.py`, `test_ir_config_parameter.py`,
  `test_default_parameters_seed.py`, `test_login_procedure.py`,
  `tests/unit/tools/test_hmac_contract.py` y el subconjunto derivado de los
  consumidores tocados.
- Control de anulación: retirar `check_access('read')` hace caer el test
  nuevo de un usuario sin `group_system`, y sólo ése.
