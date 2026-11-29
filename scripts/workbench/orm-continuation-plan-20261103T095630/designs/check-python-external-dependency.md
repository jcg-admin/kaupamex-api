# `check_python_external_dependency` con el cuerpo de la fuente

Unidad `check-python-external-dependency-0397` (TASK-API-0397), sucesora
registrada en `designs/ir-module-button-family.md`. Referencia medida en
`odoo-tools@abe4040ec1`.

## Contrato de la referencia

`odoo19c: odoo/modules/module.py:588-612`:

| Paso | Líneas |
|---|---|
| `Requirement(pydep)`; `InvalidRequirement` → `ValueError` con su texto | `:589-593` |
| marcador de entorno que no aplica → se ignora (log `debug`) | `:594-599` |
| `importlib.metadata.version(requirement.name)` | `:600-601` |
| distribución ausente: `importlib.import_module(pydep)` como compatibilidad, con `warning`; si tampoco importa → `MissingDependency("External dependency {dependency!r} not installed: %s", pydep)` | `:602-610` |
| especificador de versión no satisfecho → `MissingDependency("External dependency version mismatch: …")` | `:611-612` |

## Estado del puerto, medido

`src/modules/module.py`, `check_python_external_dependency`: mapa propio de
nombres (`python-ldap` → `ldap`, `python-magic` → `magic`), guion por guion
bajo y `importlib.util.find_spec`. No lee marcadores ni versiones y nunca
levanta `ValueError`.

Manifiestos del árbol con dependencias Python, por distribución
(`importlib.metadata.version`) y por importación (`find_spec`) en el entorno
del proyecto:

| Manifiesto | Dependencia | Distribución | Importable |
|---|---|---|---|
| `addons/authz_oauth` | `requests` | 2.34.2 | sí |
| `addons/auto_backup` | `paramiko` | 5.0.0 | sí |
| `addons/authz_passkey` | `webauthn` | 2.8.0 | sí |
| `addons/authz_ldap` | `python-ldap` | no instalada | no |

Los dos caminos dan el mismo veredicto en los cuatro: el mapa de nombres no
compra nada que `importlib.metadata` no dé por la distribución.

**Dependencia de biblioteca.** La fuente importa
`packaging.requirements.Requirement`. `packaging` 26.2 está en `uv.lock`
sólo como dependencia transitiva; esta unidad la declara en `pyproject.toml`
para no depender de que otro paquete la arrastre.

## Lo que esta unidad hará

1. Portar el cuerpo `:588-612` verbatim, con `_logger` de este módulo.
2. Retirar el mapa de nombres.
3. Declarar `packaging` en `pyproject.toml`.

Pruebas (RED), en `tests/unit/modules/test_manifest_class.py` o un archivo
propio: una distribución instalada pasa; una ausente levanta
`MissingDependency` con `dependency`; un especificador que no se cumple
(`requests<1`) levanta el desajuste; un marcador que no aplica
(`requests; python_version < "3"`) se ignora; una especificación inválida
levanta `ValueError`.

## Medido al implementar

Prueba: `tests/unit/modules/test_python_external_dependency.py` (5 casos).
`packaging>=26.2` declarado en `pyproject.toml`; `uv lock` sólo añadió la
línea de la dependencia directa (la versión bloqueada no cambió).

Anulaciones, con `test_manifest_class.py` en el subconjunto (13 casos),
restauradas y comprobadas con `cmp`:

| Anulación | Resultado |
|---|---|
| sin la comprobación del especificador | 1 failed (`test_an_unmet_version_specifier_is_a_mismatch`) |
| sin la comprobación del marcador | 1 failed (`test_a_marker_that_does_not_apply_is_ignored`) |
