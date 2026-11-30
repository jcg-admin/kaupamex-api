# ci-multidb en `provision` excede su presupuesto: diagnóstico pendiente

Creado: 2026-11-30T22:21:08 (UTC). TASK-API-0485. Precedente: `designs/multidb-gate-cost.md`.

## Medido

| Revisión | Migraciones en `src/addons` | prueba 1 (`--create-db`) | fixture de dos bases | pytest |
|---|---|---|---|---|
| `3342b8b2` | 161 | 2 424 s | 4 873 s | 7 321 s, 15 passed |
| `0ab8f918` | 164 | 3 597 s | 6 641 s | 10 265 s, 15 passed |
| `d2cc51b5` | — | — | — | `timeout` a 10 800 s |
| `6a5377bd` | 217 | ≈ 3 300 s (passed a los ~55 min) | no terminó | `timeout` a 10 800 s |

Presupuesto: `PYTEST_BUDGET = 3 * 3600` (`scripts/run_multidb_isolation.py:41`).
El conteo de migraciones sale de `git ls-tree -r --name-only <rev> -- src/addons`
filtrado por `/migrations/0*.py`; los tiempos, de los `junit_isolation.xml` y
`record.json` de `outputs/gates/ci-multidb-<rev>/`.

*Métrica:* reloj de pared por caso y número de archivos de migración.
*Ciega a:* el reparto del tiempo entre migraciones de esquema, `RunPython`
(`ComputeStoredFields`) y el paso de datos de `post_migrate`; y a la carga de
la máquina durante cada ejecución.

## Lo que la medición ya descarta

- **No es el número de migraciones.** De `3342b8b2` a `0ab8f918` se añaden 3 y
  el `migrate` completo tarda un 48 % más (2 424 → 3 597 s en la prueba 1).
- **No es un bloqueo.** Durante la ejecución de `6a5377bd`, `pytest` estuvo al
  98 % de CPU las tres horas, con el caso 1 ya aprobado: trabaja, no espera.

## Por qué no basta `clone`

`clone` sólo es admisible para cambios sin migraciones
(`multidb-gate-cost.md`, «Cuándo no sirve»). Las unidades desde `0ab8f918`
añaden migraciones (`0168`, `0169`), así que el modo exigido es `provision`, y
ese modo ya no cabe en el presupuesto.

## Plan

1. Medir `migrate -v 2` (Django imprime el tiempo de cada migración con
   verbosidad ≥ 2) sobre una base vacía desechable, sin otra carga en la
   máquina, para las revisiones `3342b8b2` y la cabeza.
2. Con el reparto a la vista, decidir entre: corregir la migración o el paso del
   ORM que creció (si uno domina), o subir el presupuesto con la cifra medida.
   Subirlo sin medir esconde el crecimiento.

## Lo que este diseño no cierra

La causa del crecimiento. Condición de cierre: la tabla de tiempos por migración
del paso 1.
