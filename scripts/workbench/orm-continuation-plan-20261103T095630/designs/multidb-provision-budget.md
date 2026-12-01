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

## Medición por migración (2026-12-01, `5857b68a`)

`migrate -v 2` sobre una base vacía desechable, sin otra carga en la máquina
(`outputs/migrate-timing-5857b68a/`: `per-migration.tsv` y `run.txt`).

| Grupo | Migraciones | Segundos | Parte |
|---|---|---|---|
| total (reloj de pared) | 902 | 3 502 | — |
| suma de las 902 | 902 | 3 453 | 100 % |
| `*_log_access_*` (columnas, nombres de fecha, nombres de autoría, autoinyección) | 231 | 2 019 | 58 % |
| `test_orm` (todas) | — | 522 | 15 % |

Las cuatro de más de 60 s: `test_orm.0047_log_access_date_names` 196,8 s,
`test_orm.0048_log_access_user_column_names` 137,0 s,
`test_orm.0046_log_access_user_columns` 135,1 s y
`base.0112_log_access_user_column_names` 71,6 s.

*Métrica:* el tiempo que Django imprime por migración con verbosidad 2.
*Ciega a:* el reparto dentro de una migración entre SQL y el recálculo del
estado de migraciones; y al paso de `post_migrate` (la diferencia entre el
reloj de pared y la suma, 49 s).

### Por qué tardan: el estado de migraciones, no el SQL

Durante esas migraciones la base está inactiva entre sentencias cortas
(`pg_stat_activity`: `idle`, `COMMIT`) y el proceso de `migrate` al 98 % de
CPU. `test_orm.0047` son 159 operaciones —106 `RenameField` y 53
`AlterModelOptions`— y tarda 197 s: unos 1,2 s por operación, que es Django
recalculando el estado de la app (56 modelos relacionados entre sí) tras cada
una. El renombrado de columnas en sí es un cambio de catálogo.

## Conclusión

El gate en `provision` hace tres `migrate` completos (`default` y las dos bases
de empresa): ≈ 3 × 3 500 s, que ya es el presupuesto de 10 800 s. No cabe, y
no es una regresión del ORM: es el coste de la historia de migraciones, más de
la mitad en la familia `log_access` de TASK-API-0485.

## Lo que este diseño no cierra

Cómo devolver a `provision` una evidencia multibase. Las salidas, con su
coste, quedan para decisión del ejecutor, porque dos de ellas cambian la
historia de migraciones que comparten las bases existentes:

| Opción | Qué hace | Riesgo |
|---|---|---|
| `squashmigrations` de la familia `log_access` por app (`replaces`) | el optimizador funde las tres o cuatro migraciones de cada app; una base nueva aplica una sola | historia de migraciones nueva; las bases existentes siguen por `replaces`, pero hay que verificar que el optimizador conserva `RunSQL` y el orden de la vista `res_device` |
| aplastar la historia de `test_orm` | `test_orm` es una app de prueba: 522 s sin contrato de producto | sólo afecta a bases de prueba; sigue siendo historia nueva |
| subir `PYTEST_BUDGET` a la cifra medida (≈ 3 × 3 500 s + margen) | el gate vuelve a terminar | no corrige nada y crece con cada migración |

Sucesor: `multidb-provision-migration-history-0485`, a la espera de la
decisión. Mientras tanto, las unidades con migraciones quedan sin veredicto de
ci-multidb y lo declaran.
