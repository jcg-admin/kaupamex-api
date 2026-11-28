# La clase `Manifest` de `odoo/modules/module.py`, completa

Unidad independiente que habilita `IrModule._get_icon_image` y el porte de
`update_list`. TASK-API-0397. Referencia medida en `odoo-tools@abe4040ec1`.

## Contrato medido en la referencia

`odoo19c: odoo/modules/module.py`:

- `:52-54` `MODULE_NAME_RE = re.compile(r'^\w{1,256}$')`, `MANIFEST_NAMES` y
  `README = ['README.rst', 'README.md', 'README.txt', 'README']`.
- `:177-337` `class Manifest(Mapping[str, typing.Any])`:
  - `__init__(*, path, manifest_content)`, que exige ruta absoluta y nombre
    válido;
  - `addons_path`;
  - `__manifest_cached`, que es `_load_manifest(name, content)`;
  - `description` (si falta, lee el README), `version` (si falla,
    `adapt_version('1.0')`), `icon` (`get_module_icon`) y `static_path`;
  - `__getitem__` con las cinco claves derivadas y el resto copiado;
  - `raw_value`, y `__iter__` (claves del manifest más las derivadas);
  - `check_manifest_dependencies`;
  - `__bool__`, `__len__` y `__repr__`;
  - `_get_manifest_from_addons` (con `lru_cache`), `for_addon`, `_from_path` y
    `all_addon_manifests`.
- `:380-396` `get_module_icon(module)`.

## Estado del puerto, medido

- `src/modules/module.py:117-149` declara una `Manifest` reducida: constructor
  `(name, path, data)`, `Mapping` y `__getattr__`. Le faltan todos los
  miembros de arriba salvo `__getitem__`, `__iter__`, `__len__` y `__repr__`.
  Además, en el puerto esos cuatro tienen otro cuerpo.
- `MODULE_NAME_RE`, `README` y `get_module_icon` no existen. `MANIFEST_NAMES`
  sí (`:48`).
- Un solo constructor la llama: `get_manifest` (`:259`).
- El papel de `odoo.addons.__path__` lo hace aquí `ADDONS_PATHS` (`:66`), que
  `get_module_path` ya recorre con la misma precedencia (`:152-160`).
- Tres consumidores declaran la ausencia como divergencia:
  - `addons/project_todo/models/res_users.py:36-37` (`for_addon`);
  - `addons/base_setup/controllers/kpi.py:48` (`all_addon_manifests`);
  - `addons/web/controllers/webmanifest.py:49,319` (`for_addon`).

  Son sucesores de esta unidad. Se registran aquí y se cierran después.

## Lo que esta unidad hace

1. Porta `MODULE_NAME_RE`, `README`, `get_module_icon` y `Manifest` completa,
   con el constructor por palabra clave de la fuente. `get_manifest` pasa a
   `Manifest(path=..., manifest_content=...)`.
2. El recorrido de `odoo.addons.__path__` se hace sobre `ADDONS_PATHS`, el
   mismo sustituto que ya usan `get_module_path` y `initialize_sys_path`.
3. No toca a los tres consumidores (sucesores).

## Pruebas (RED)

`tests/unit/modules/test_manifest_class.py`:

- `Manifest.for_addon('base')` devuelve un `Manifest` con `name == 'base'`;
  un nombre inválido devuelve `None`; uno ausente, `None`.
- `Manifest.for_addon('base').addons_path` es el directorio padre;
  `version` está adaptada; `icon` termina en `.png`.
- `__getitem__('description')` cae al README cuando el manifest no la trae;
  `raw_value('depends')` es una copia.
- `all_addon_manifests()` está ordenada por nombre y contiene `base`.
- `Manifest(path='relativa', manifest_content={})` falla por la aserción de
  ruta absoluta; un nombre inválido levanta `FileNotFoundError`.

## Medido

| Símbolo | Archivo | Fuente |
|---|---|---|
| `MODULE_NAME_RE`, `README` | `src/modules/module.py` | `odoo19c: odoo/modules/module.py:52-54` |
| `Manifest` (todos sus miembros) | ídem | `odoo19c: odoo/modules/module.py:177-337` |
| `get_module_icon` | ídem | `odoo19c: odoo/modules/module.py:380-396` |
| `get_manifest` construye por palabra clave | ídem | `odoo19c: odoo/modules/module.py:177-185` |

Prueba: `tests/unit/modules/test_manifest_class.py`.
