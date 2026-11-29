# Adopción de `BaseModel`: `ir.profile`

Unidad hija `basemodel-adoption-ir-profile-0397` del paraguas
`basemodel-adoption-0397` (`designs/basemodel-adoption-program.md`).
Referencia medida en `odoo-tools@abe4040ec1`.

## Por qué éste primero

Censo de modelos de `base` con `_name` fuera de `BaseModel`, medido el
2026-11-29 (`apps.get_models()` cruzado con `issubclass(m, BaseModel)`): 26
en `base`, 8 en `account`. Por archivos que nombran la clase (`grep -rlw`
en `src`, `addons`, `tests`): `IrProfile` 6, el mínimo; `ResCompany` 510, el
máximo. `ir.profile` no tiene `Many2one` a otro modelo ni otro modelo lo
referencia, así que es un grupo coherente de uno.

## Contrato de la referencia

`odoo19c: odoo/addons/base/models/ir_profile.py:21-229`: `class
IrProfile(models.Model)` con `_name`, `_description`, `_log_access = False`,
`_order = 'session desc, id desc'`, `_allow_sudo_commands = False`; sus
métodos operan sobre el recordset (`self` es el conjunto):
`_gc_profile` (`:52-58`, `self.sudo().search(domain, limit=…).unlink()`),
`_has_memory_traces` (`:60-68`), `_get_memory_data` (`:70-88`), los tres
calculados (`:90-100`, `:161-164`), `_default_profile_params`,
`_parse_params`, `_generate_speedscope`, `_add_outputs` (`:102-159`),
`_enabled_until` (`:166-172`), `set_profiling` (`:174-221`) y
`action_view_speedscope` (`:223-229`). ACL: `access_ir_profile`, grupo
`group_system`, 1/1/1/1 (`base/security/ir.model.access.csv:143`).

## Estado del puerto, medido

`src/addons/base/models/ir_profile.py`: `IrProfile(ProfileSetMixin,
TimeStampedModel)` con `IrProfileQuerySet` e `IrProfileManager`. El docstring
de `ProfileSetMixin` lo dice: siete métodos viven en un mixin porque «aquí
esas dos formas [singleton y recordset] son dos tipos de Python distintos», y
`_profiles()` es «el único símbolo inventado del archivo». Con `BaseModel`
esa diferencia desaparece: `self` es el recordset, como en la fuente.
`_gc_profile` filtra y borra por `QuerySet`. La ACL ya está sembrada
(`src/addons/base/security/ir_model_access.py:582`).

## Lo que esta unidad hace

1. `IrProfile(models.BaseModel, TimeStampedModel)`, con sus atributos de
   clase.
2. Retira `ProfileSetMixin`, `_profiles`, `IrProfileQuerySet` e
   `IrProfileManager`; los siete métodos vuelven al modelo con el cuerpo de
   la fuente sobre `self`. El aplazamiento de las trazas (`prefetch=False`
   en la fuente) se mide antes de decidir su forma.
3. `_gc_profile` con el cuerpo de la fuente (`search` + `unlink`).
4. Consumidores medidos: `addons/web/models/ir_http.py`,
   `src/addons/base/models/__init__.py`, la migración del cron de
   autovacío y las dos pruebas (`tests/unit/tools/test_profiler.py`,
   `tests/integration/test_orm/test_contract_models_transient_vacuum.py`).

Prueba del paraguas: `tests/unit/orm/test_basemodel_reach.py` (`base` sigue
en `PENDING` hasta que salga el último de sus 26).

## Medido al implementar

- El aplazamiento de las trazas se declara con `prefetch=False` en el campo,
  como la fuente: `Field` tiene el atributo `prefetch` (`src/orm/fields.py`,
  `_FIELD_CLASS_ATTRIBUTES`), así que el `IrProfileManager` con
  `.defer(...)` sobraba. Sin cambio de esquema (`makemigrations base
  --check`: sin cambios).
- `ir.autovacuum` ya entrega a un `BaseModel` su recordset vacío
  (`_call_vacuum_method`, `src/addons/base/models/ir_autovacuum.py:85-105`),
  así que `_gc_profile` es el método de instancia de la fuente.
- La unión `(a | b)` del `QuerySet` reordenaba por `_order`; la del
  recordset conserva el orden de los operandos, como la fuente. Lo midió la
  prueba de la línea base de memoria (`[0, -30]` con el `QuerySet`).
- `set_profiling` y `_enabled_until` quedan como estaban (`request`
  explícito, `SystemParameter`), divergencias ya declaradas en la cabecera
  del módulo.

## Símbolos

| Símbolo | Archivo | Fuente |
|---|---|---|
| `IrProfile.init_stack_trace` (`prefetch=False`) | `src/addons/base/models/ir_profile.py` | `odoo19c: odoo/addons/base/models/ir_profile.py:37` |
| `IrProfile.sql`, `IrProfile.traces_async`, `IrProfile.traces_sync`, `IrProfile.others`, `IrProfile.qweb` (`prefetch=False`) | ídem | `odoo19c: odoo/addons/base/models/ir_profile.py:39-44` |
| `IrProfile._gc_profile` | `src/addons/base/models/ir_profile.py` | `odoo19c: odoo/addons/base/models/ir_profile.py:52-58` |
| `IrProfile._has_memory_traces` | ídem | `odoo19c: odoo/addons/base/models/ir_profile.py:60-68` |
| `IrProfile._get_memory_data` | ídem | `odoo19c: odoo/addons/base/models/ir_profile.py:70-88` |
| `IrProfile._compute_config_url` | ídem | `odoo19c: odoo/addons/base/models/ir_profile.py:90-92` |
| `IrProfile._compute_speedscope` | ídem | `odoo19c: odoo/addons/base/models/ir_profile.py:94-100` |
| `IrProfile._default_profile_params` | ídem | `odoo19c: odoo/addons/base/models/ir_profile.py:102-112` |
| `IrProfile._parse_params` | ídem | `odoo19c: odoo/addons/base/models/ir_profile.py:114-125` |
| `IrProfile._generate_speedscope` | ídem | `odoo19c: odoo/addons/base/models/ir_profile.py:127-145` |
| `IrProfile._add_outputs` | ídem | `odoo19c: odoo/addons/base/models/ir_profile.py:147-159` |
| `IrProfile._compute_speedscope_url` | ídem | `odoo19c: odoo/addons/base/models/ir_profile.py:161-164` |
| `IrProfile.action_view_speedscope` | ídem | `odoo19c: odoo/addons/base/models/ir_profile.py:223-229` |

Prueba: `tests/unit/base/test_ir_profile_basemodel.py` (8 casos).

| Anulación | Resultado |
|---|---|
| `_gc_profile` sin `unlink` | 1 failed (`test_gc_profile_unlinks_the_old_profiles_through_the_recordset`) |
| la línea base de memoria se reinicia por perfil | 1 failed (`test_memory_data_is_baselined_across_the_recordset`) |
