# `res.users.apikeys` sobre `BaseModel`, con su seguridad

Unidad hija `basemodel-adoption-res-users-apikeys-0397` del paraguas
`basemodel-adoption-0397` (TASK-API-0397), con la forma de
`basemodel-adoption-authz-totp.md`: su hermano por prototipo,
`auth_totp.device`, ya es `(models.BaseModel, _ResUsersApikeysBase)`.

## Contrato medido en la referencia

- `odoo19c: odoo/addons/base/models/res_users.py:1519-1720`: `_name`,
  `_description = 'Users API Keys'`, `_auto = False`,
  `_allow_sudo_commands = False`; campos `name`, `user_id`, `scope`,
  `create_date`, `expiration_date`; métodos `init`, `remove`, `_remove`,
  `_check_credentials`, `_check_expiration_date`, `_generate`,
  `_ensure_can_manage_keys_programmatically`, `generate`, `revoke`,
  `_gc_user_apikeys`.
- `odoo19c: odoo/addons/base/security/ir.model.access.csv:92-93`:
  `access_res_users_apikeys_access_employee` (`group_user`, 1,0,0,0) y
  `access_res_users_apikeys_access_portal` (`group_portal`, 1,0,0,0).
  Las filas `:94-96` son de los asistentes `.description` y `.show`, que
  este árbol no porta (divergencia 5 del docstring, sucesor #490).
- `odoo19c: odoo/addons/base/security/base_security.xml:185-205`: reglas
  `api_key_public` (`[(0,'=',1)]`, `group_public`), `api_key_user`
  (`[('user_id','=',user.id)]`, `group_portal` + `group_user`) y
  `api_key_admin` (`[(1,'=',1)]`, `group_system`).

## La prosa heredada, validada

- El punto 5 del docstring de `_ResUsersApikeysBase` dice que
  `check_access_make_key` *«no tiene contraparte todavía»*. Es falso:
  existe como classmethod de la base y lo prueba
  `tests/unit/base/test_apikeys_access_make_key.py`. Se corrige.
- Los métodos siguen siendo `classmethod` por el prototipo (`cls` es el
  modelo concreto), la misma forma que ya mide `auth_totp.device`; el
  acceso por `objects` no pasa por `check_access`, así que `generate`,
  `revoke` y el barrido no cambian de conducta.

## Cambios

1. `ResUsersApikeys` deriva de `(models.BaseModel, _ResUsersApikeysBase)`.
2. Las tres reglas en `base_security.py`, sembradas por una migración.
   Las dos filas de ACL ya estaban: `_ACCESS` se deriva del CSV completo
   (`test_base_acl_derived.py`); añadirlas a mano las duplicaba y
   `test_each_row_is_unique_by_name_model_and_group` lo atrapó.
3. El sembrador de reglas identifica por `(name, model_name)`: la fuente
   repite los tres nombres en `auth_totp.device`, y con el nombre como
   única clave las reglas de `base` caían sobre las del dispositivo y no
   se creaban.
4. Corrección del punto 5 del docstring.

## Pruebas

`tests/unit/base/test_res_users_apikeys_basemodel.py`: el modelo es
`BaseModel` con `_name`/`_description`; las dos filas de ACL; las tres
reglas; por el entorno, un interno lee sólo sus claves, el administrador
lee todas, y ningún interno escribe.

## Medido

| Símbolo | Archivo | Fuente |
|---|---|---|
| `ResUsersApikeys` sobre `models.BaseModel` | `src/addons/base/models/res_users.py` | `odoo19c: odoo/addons/base/models/res_users.py:1519-1523` |
| reglas `api_key_public`, `api_key_user`, `api_key_admin` | `src/addons/base/security/base_security.py` | `odoo19c: odoo/addons/base/security/base_security.xml:185-205` |
| `_seed_rules` idempotente por `(name, model_name)` | `src/addons/base/security/base_security.py` | `odoo19c: addons/auth_totp/security/security.xml` (los mismos tres nombres sobre otro modelo) |
| migración `0164_seed_res_users_apikeys_security` (siembra ACL y reglas) | `src/addons/base/migrations/0164_seed_res_users_apikeys_security.py` | `odoo19c: odoo/addons/base/security/base_security.xml:185-205`, `ir.model.access.csv:92-93` |

Prueba: `tests/unit/base/test_res_users_apikeys_basemodel.py`.

Anulación: con `ResUsersApikeys` sobre `_ResUsersApikeysBase` sola caen
las cuatro pruebas de tipo y de entorno; con el sembrador por nombre a
secas, las reglas de `base` no se crean y caen las dos de reglas y de
lectura propia (medido antes del cambio: 2 failed, 4 passed).
