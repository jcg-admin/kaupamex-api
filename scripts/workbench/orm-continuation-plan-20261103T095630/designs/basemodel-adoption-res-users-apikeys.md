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
2. Las dos filas de ACL en `src/addons/base/security/ir_model_access.py` y
   las tres reglas en `base_security.py`, sembradas por una migración.
3. Corrección del punto 5 del docstring.

## Pruebas

`tests/unit/base/test_res_users_apikeys_basemodel.py`: el modelo es
`BaseModel` con `_name`/`_description`; las dos filas de ACL; las tres
reglas; por el entorno, un interno lee sólo sus claves, el administrador
lee todas, y ningún interno escribe.
