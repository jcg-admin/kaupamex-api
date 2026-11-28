# Consumidores de `Manifest`: proveedores KPI y nombre de la app acotada

Sucesora de `designs/modules-manifest-class.md`, que registró tres
consumidores que declaraban la ausencia de `Manifest.for_addon` o
`Manifest.all_addon_manifests`. TASK-API-0397. Referencia medida en
`odoo-tools@abe4040ec1`.

## Contrato medido en la referencia

- `odoo19c: addons/base_setup/controllers/kpi.py:34` recorre
  `Manifest.all_addon_manifests()` y nombra cada addon con `manifest.name`
  (`:46`, `:53`, `:56`, `:58`, `:62`, `:66`, `:69`). Lee la clave con el literal
  `'kpi_providers'` (`:39`).
- `odoo19c: addons/web/controllers/webmanifest.py:169-173`
  `_get_scoped_app_name` devuelve `manifest['name']` de
  `modules.Manifest.for_addon(app_id, display_warning=False)`, y si no hay
  manifiesto devuelve `app_id`.

## Estado del puerto, medido

- `addons/base_setup/controllers/kpi.py:95-96` recorre `get_modules()` y
  llama a `get_manifest(name)` por cada nombre. La divergencia que declara
  (`:48-51`) daba como motivo que `all_addon_manifests` no existía. Desde
  `dbd3cb8a` existe, así que la divergencia ya no tiene motivo.
- `kpi.py:76` declara `KPI_PROVIDERS_KEY`, una constante que la fuente no
  tiene. Sólo la usa `:102`. Se retira y se usa el literal de la fuente.
- `addons/web/controllers/webmanifest.py:316-329` consulta
  `IrModule.objects.filter(name=app_id).first().shortdesc`. Cambia la fuente
  del dato: la fila de base de datos en lugar del manifiesto en disco. Una
  base sin la fila sincronizada da el identificador crudo aunque el addon
  esté en disco. Se porta a `Manifest.for_addon`.
- `addons/project_todo/models/res_users.py` sigue bloqueado por
  `_get_activity_groups`, que no está portado en `mail` (0 hits). Contar con
  `for_addon` no lo desbloquea. Queda fuera de esta unidad.

## Pruebas (RED)

`tests/unit/base_setup/test_kpi_providers_manifest.py`:

- Con `Manifest.all_addon_manifests` sustituido por dos manifiestos falsos,
  uno sin `kpi_providers` y otro con un proveedor `':function'` válido, sólo
  sale la terna del segundo, nombrada con `manifest.name`.
- Un proveedor inválido (`'.rel:fn'`) se registra en el log con el nombre del
  manifiesto.

`tests/unit/web/test_scoped_app_name.py`:

- `_get_scoped_app_name('base')` es el `name` del manifiesto de `base`.
- Un identificador sin addon en disco devuelve el identificador.

## Medido

| Símbolo | Archivo | Fuente |
|---|---|---|
| `_get_kpi_providers` recorre `Manifest.all_addon_manifests` | `addons/base_setup/controllers/kpi.py` | `odoo19c: addons/base_setup/controllers/kpi.py:20-70` |
| `_get_scoped_app_name`, verbatim | `addons/web/controllers/webmanifest.py` | `odoo19c: addons/web/controllers/webmanifest.py:169-173` |

Pruebas: `tests/unit/base_setup/test_kpi_providers_manifest.py` y
`tests/unit/web/test_scoped_app_name.py`.

## Anulaciones, medidas

Sobre las dos pruebas (4 casos), con `annul-consumers.py`. La restauración,
comprobada con `cmp`, dio `True`.

| Retirado | Casos que caen |
|---|---|
| barrido `Manifest.all_addon_manifests()` (cambiado a `()`) | `test_only_declared_providers_come_out_named_by_the_manifest`, `test_an_invalid_provider_is_logged_with_the_manifest_name` |
| `manifest.name` en el aviso de ruta inválida | `test_an_invalid_provider_is_logged_with_the_manifest_name` |
| `manifest['name']` de `_get_scoped_app_name` | `test_the_name_comes_from_the_manifest_on_disk` |

El caso del identificador sin manifiesto pasaba ya con la versión anterior
(sin fila en `ir.module.module` también devolvía el identificador). Se
conserva como control positivo: fija la segunda rama de la fuente.
