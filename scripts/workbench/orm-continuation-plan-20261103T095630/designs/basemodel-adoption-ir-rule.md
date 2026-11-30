# Adopción de BaseModel en `ir.rule`: la clase y su camino de escritura

Unidad `basemodel-adoption-ir-rule-0397` (TASK-API-0397). Fuente:
`odoo19c: odoo/addons/base/models/ir_rule.py:15-279` (`odoo-tools@abe4040ec1`).
Puerto: `src/addons/base/models/ir_rule.py`. Escrito 2026-11-30T16:44:52,
antes de tocar código. Censo de partida: `research-ir-rule.md` del
scratchpad de la sesión, resumido aquí en lo que la unidad necesita.

`ir.rule` gobierna el acceso por fila. Esta unidad cambia la **clase** y su
**escritura**, y deja intacto el contrato de evaluación que consumen
`AccessQuerySet._check_access`, `BaseModel._search` y `RuleScopedManager`:
cambiarlo a la vez que la clase mezcla dos riesgos en un mismo diff.

## Contrato de la fuente (los símbolos de esta unidad)

| Símbolo | Fuente | Contrato |
|---|---|---|
| clase | `:15` | `models.Model` de la fuente, o sea `BaseModel` aquí |
| `_compute_global` | `:53-56` | `@api.depends('groups')`, recorre el recordset: `rule['global'] = not rule.groups` |
| `_check_model_name` | `:58-62` | `@api.constrains('model_id')`: ninguna regla sobre `ir.rule` |
| `_check_domain` | `:64-74` | `@api.constrains('active', 'domain_force', 'model_id')`: el dominio se evalúa y se valida contra el modelo |
| `unlink` | `:185-188` | `clear_cache()` del registro |
| `create` | `:190-196` | `@api.model_create_multi`; `flush_all()` y `clear_cache()` |
| `write` | `:198-206` | `flush_all()` y `clear_cache()` |
| `_make_access_error` | `:208-268` | recibe un **recordset** del modelo protegido |

## Medido en el puerto

- `IrRule(TimeStampedModel)`, sin `BaseModel`.
- `_check_model_name` y `_check_domain` no llevan `@api.constrains`: los
  llaman `clean()` y `save()`.
- `_compute_global` trata `self` como un registro, no recorre un recordset.
- No existen `create`, `write` ni `unlink`; `save()` invalida la caché sin
  `flush_all()`, y el borrado lo cubre la señal `post_delete`
  (`_clear_caches_after_unlink`), que también ve el borrado en masa.
- `_make_access_error` usa la API de `QuerySet` (`records.model`,
  `records.values_list`), y `BaseModel._fetch_field`
  (`orm/models.py:10945-10946`) le pasa un recordset de `BaseModel`. Por
  confirmar con una prueba antes de tocarlo.
- ACL igual a la fuente (`ir_model_access.py:213-217`).

## Diseño

1. `class IrRule(models.BaseModel, TimeStampedModel)`. Los métodos de
   evaluación siguen siendo `classmethod` con `group_ids` y `user`: el
   envoltorio `_EnvClassmethod` los deja invocables desde la clase y desde un
   recordset, y sus tres consumidores no cambian.
2. `_check_model_name` con `@api.constrains('model_id')` y `_check_domain` con
   `@api.constrains('active', 'domain_force', 'model_id')`, recorriendo el
   recordset. `clean()` y `save()` las siguen llamando para la puerta de Django
   (siembra con `get_or_create`).
3. `_compute_global` recorre el recordset, como la fuente.
4. `create` (`@api.model_create_multi` de clase), `write` y `unlink` con el
   cuerpo de la fuente: `flush_all()` y `clear_cache()`. `save()` y la señal
   `post_delete` se quedan para la puerta de Django y el borrado en masa.
5. `_make_access_error` acepta el recordset de `BaseModel` que le pasa
   `_fetch_field`: el modelo sale de `records._name` y los ids de
   `records.ids` cuando no es un `QuerySet`. Primero una prueba que lo
   ejercite y confirme el fallo.
6. Las búsquedas que el propio módulo hace sobre `ir.rule` como
   `BaseModel` van con `sudo()`, como `rules.sudo()` de la fuente (`:160`).

## Fuera de esta unidad, con sucesor

- `_get_failing` con el contrato de la fuente (devuelve las **reglas** que
  fallan) junto con el flujo de `_check_access` que lo consume
  (`self.sudo().filtered_domain(domain)`). Cambiar uno sin el otro invierte el
  significado de `forbidden.exists()` y concede acceso en silencio. Sucesor:
  `ir-rule-failing-rules-contract-0397`.
- `_compute_domain`, `_eval_context`, `_compute_domain_keys` y
  `_compute_domain_context_values` como métodos `@api.model` que leen el
  entorno, con la clave `self.env.uid`, `self.env.su` de la fuente y
  `tools.conditional` sobre `dev_mode`. Sucesor:
  `ir-rule-compute-domain-from-env-0397`.
- `model_id` obligatorio y `_get_rules` con el SQL de la fuente sobre la
  columna `global`; hoy `model_id` admite nulos y existe la columna propia
  `model_name`. Sucesor: `ir-rule-model-id-required-0397`.
- `_no_access_rights` como `models.Constraint` de clase: contrato de objetos de
  tabla (tarea #58).

## Pruebas

Nuevo `tests/unit/base/test_ir_rule_basemodel.py`:

- `env['ir.rule'].create` y `write` invalidan el dominio memorizado: la
  segunda llamada a `_compute_domain` ve la regla nueva o editada.
- `unlink` desde el recordset invalida igual.
- una regla sobre `ir.rule` da `ValidationError` por `create`, y un dominio
  inválido por `write` (las dos `@api.constrains`).
- `global` sigue a `groups` sobre varios registros a la vez.
- `_make_access_error` con un recordset de `BaseModel` da el `AccessError`
  con su descripción.

Controles de anulación, corregidos al implementar: los dos que este diseño
nombraba **no discriminan**. `BaseModel.write` termina en `save()`, que ya
invalida la caché y llama a las dos comprobaciones, así que retirar
`clear_cache()` de `write` o `@api.constrains` de `_check_domain` no hace caer
nada: miden la puerta de Django, no lo nuevo. Los controles miden lo que la
unidad añade:

- devolver `_compute_global` a un solo registro hace caer exactamente la
  aserción de varios registros;
- retirar la conversión del recordset en `_make_access_error` hace caer
  exactamente la del recordset de `BaseModel`, que antes daba
  `AttributeError: 'ResLang' object has no attribute 'model'` en vez del
  `AccessError` (confirmado con la prueba en rojo).

La siembra (`base_security._seed_rules`) escribía `record.groups.set(...)`;
con `BaseModel` el campo lee un recordset, así que escribe por
`orm.commands.related_manager`, el gestor de Django de su base.

Subconjunto derivado: la sección «Tests exercising ir.rule» del censo.
