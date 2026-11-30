# Adopción de `BaseModel` en `res.bank` y `res.partner.bank`

Unidad hija del paraguas `basemodel-adoption-0397` (TASK-API-0397). Fuente:
`odoo19c: odoo/addons/base/models/res_bank.py` (odoo-tools@abe4040ec1).
Las dos clases se adoptan juntas porque `res.partner.bank.bank_id` apunta a
`res.bank`, así que la una se refiere a la otra.

## Lo que el puerto tiene hoy, medido

- Las dos clases heredan `models.Model` de Django, junto con
  `DefaultGetMixin` y `RecordLoaderMixin`.
- `ResBank` normaliza el BIC en `save()`. La fuente lo hace en `create` y en
  `write` (`:50-60`).
- `ResPartnerBank` deriva `sanitized_acc_number` y `acc_type` en `save()`.
  En la fuente son `compute` (`:111-114`, `:123-126`), y además
  `_sanitize_vals` (`:149-153`) actúa en `create` y `write` (`:155-163`).
- Faltan en el puerto, contra la fuente:
  - `_compute_account_holder_name` (`:128-131`), con
    `acc_holder_name` almacenado, calculado y escribible;
  - `_compute_display_name` (`:139-142`);
  - `_compute_color` y el campo `color` (`:144-147`);
  - `_search_acc_number` (`:116-121`), el `search=` de `acc_number`;
  - `action_archive_bank` (`:165-172`);
  - `unlink`, que archiva en vez de borrar (`:174-180`);
  - `_user_can_trust` (`:182-184`);
  - `_find_or_create_bank_account` (`:186-222`).
- `company_id` es un `related='partner_id.company_id'` almacenado
  (`:101`). El puerto no lo declara.
- Los `ir.model.access` de los dos modelos ya están portados
  (`src/addons/base/security/ir_model_access.py`, filas `res_bank*` y
  `res_partner_bank*`).

## Qué cambia

1. Las dos clases pasan a `(models.BaseModel, TimeStampedModel)`, con los
   atributos de clase de la fuente. `_check_company_domain` vuelve a la
   asignación pelada de `:78`, porque en un `BaseModel` el consumidor es un
   recordset.
2. `ResBank.create`/`write` normalizan el BIC como `:50-60`. Se retira el
   `save()` y también `_sanitize_bic`, que no es un símbolo de la fuente.
3. `ResPartnerBank`:
   - `sanitized_acc_number` se vuelve `compute` almacenado;
   - `acc_type` se vuelve `compute` no almacenado, con
     `selection=lambda x: x.env['res.partner.bank'].get_supported_account_types()`;
   - `acc_holder_name` se vuelve `compute` almacenado con `readonly=False`;
   - se añaden `color` y `company_id` (`related`, `store=True`);
   - `_sanitize_vals`, `create`, `write`, `unlink`, `action_archive_bank`,
     `_user_can_trust` y `_find_or_create_bank_account` siguen la fuente;
   - `get_supported_account_types`, `_get_supported_account_types` y
     `retrieve_acc_type` pasan a `@api.model`.
4. Migración:
   - la columna `acc_type` desaparece, porque en la fuente no se almacena;
   - se crea la columna `company_id`, rellenada desde el contacto;
   - `acc_holder_name` no cambia de columna;
   - se conserva `unique_partner_bank_account`, con su nombre de la fuente
     `res_partner_bank_unique_number`.
5. `base_iban` deja `save`/`clean` y adopta la forma de su fuente:
   - `create`/`write` son `overrides` con la previa en la mano
     (`odoo19c: addons/base_iban/models/res_partner_bank.py:110-128`);
   - `_check_iban` lleva `@api.constrains('acc_number')` (`:130-134`).

## Riesgo medido antes de implementar

- `acc_type` deja de ser columna. Si un consumidor filtra por ella en SQL o
  en un `filter()` de Django, se rompe. Se mide con
  `grep -rn "acc_type" addons src tests`.
- `unlink` archiva en vez de borrar. Si un consumidor espera que la fila
  desaparezca, se rompe; las pruebas que borran cuentas se ajustan a la
  fuente.
- Medido el 2026-11-30: `acc_type` no se filtra en SQL ni con `filter()` en
  ningún consumidor. Lo leen como atributo `base_iban` (`:279`, `:326`) y
  `account_qr_code_sepa` (`models/res_bank.py:271`), y como `compute` siguen
  funcionando.
- `AccountJournal.unlink` borra las cuentas con
  `objects.filter(...).delete()` (`addons/account/models/account_journal.py:387`).
  La fuente las retira con `bank_accounts.unlink()`, que archiva
  (`odoo19c: addons/account/models/account_journal.py:724-733`). El consumidor
  vuelve a esa forma.
- El recolector de `@api.constrains` (`orm/registry.py`, `_ConstraintMethods`)
  inspecciona la clase. Hay que verificar que un método instalado por
  `chain_method` conserva `_constrains`; si no lo conserva, la restricción
  se declara sobre la clase de `base` y `base_iban` sólo aporta el cuerpo.

## Símbolos

| Símbolo | Archivo | Fuente | Prueba |
|---|---|---|---|
| `sanitize_account_number` | `src/addons/base/models/res_bank.py` | `odoo19c: odoo/addons/base/models/res_bank.py:10-13` | `tests/unit/base/test_res_partner_bank.py` |
| `ResBank`, `ResBank.create`, `ResBank.write` | ídem | `odoo19c: odoo/addons/base/models/res_bank.py:16-60` | `tests/integration/base/test_res_bank.py` |
| `ResBank._compute_display_name`, `ResBank._search_display_name`, `ResBank._onchange_country_id`, `ResBank._onchange_state` | ídem | `odoo19c: odoo/addons/base/models/res_bank.py:35-70` | ídem |
| `ResPartnerBank`, `ResPartnerBank.get_supported_account_types`, `ResPartnerBank._get_supported_account_types` | ídem | `odoo19c: odoo/addons/base/models/res_bank.py:73-109` | `tests/unit/base/test_res_partner_bank.py` |
| `ResPartnerBank._compute_sanitized_acc_number`, `ResPartnerBank._search_acc_number`, `ResPartnerBank._compute_acc_type`, `ResPartnerBank._compute_account_holder_name`, `ResPartnerBank.retrieve_acc_type` | ídem | `odoo19c: odoo/addons/base/models/res_bank.py:111-137` | ídem |
| `ResPartnerBank._compute_display_name`, `ResPartnerBank._compute_color`, `ResPartnerBank._sanitize_vals`, `ResPartnerBank.create`, `ResPartnerBank.write` | ídem | `odoo19c: odoo/addons/base/models/res_bank.py:139-163` | ídem |
| `ResPartnerBank.action_archive_bank`, `ResPartnerBank.unlink`, `ResPartnerBank._user_can_trust`, `ResPartnerBank._find_or_create_bank_account` | ídem | `odoo19c: odoo/addons/base/models/res_bank.py:165-222` | ídem |
| `create`, `write`, `_check_iban` (de `base_iban`) | `addons/base_iban/models/res_partner_bank.py` | `odoo19c: addons/base_iban/models/res_partner_bank.py:110-134` | `tests/unit/base_iban/test_create_write_and_check.py` |
| `AccountJournal.unlink` | `addons/account/models/account_journal.py` | `odoo19c: addons/account/models/account_journal.py:724-733` | `tests/unit/account/test_journal_payment_method_lines.py` |

## Corrección antes de implementar: dos piezas de otros modelos (2026-11-30)

El punto 3 decía que se añade `company_id` como `related='partner_id.company_id'`
almacenado. Medido al implementar, **`res.partner` no tiene `company_id`**:
la fuente lo declara en `odoo19c: odoo/addons/base/models/res_partner.py:285`,
y el `ResPartner` del puerto sólo tiene `is_company` y `company_name`
(`grep -n "company" src/addons/base/models/res_partner.py`). La cabecera de
`res_bank.py` ya lo declaraba como divergencia 1, con una cita de ordinal
(`#139`) que hoy nombra otra cosa (`ir_actions.py:91-129`).

- `company_id` de la cuenta **no se declara en esta unidad**. Sigue como
  bloqueo medido y su sucesor es `res-partner-company-id-0397`:
  portar `res.partner.company_id` y, con él, el `related` almacenado de
  `res.partner.bank` (`:101`).
- En `_find_or_create_bank_account` (`:219-222`), el `filtered_domain` usa
  `_check_company_domain(company)`, que filtra por `company_id`. Mientras no
  exista ese campo, la cuenta se filtra sólo por `active`. Es el mismo
  bloqueo, con el mismo sucesor.
- `res.company._get_company_partner_ids` (`odoo19c: odoo/addons/base/models/res_company.py:506-508`)
  no existe en el puerto. Se porta con su `@ormcache()`. La fuente vacía la
  caché al crear empresa (`:322`); el `ResCompanyManager.create` del puerto no
  lo hace, así que el porte añade ese `clear_cache()`. Sin él, una empresa
  creada después de la primera lectura no aparecería entre las propias.

| Símbolo | Archivo | Fuente | Prueba |
|---|---|---|---|
| `ResCompany._get_company_partner_ids` | `src/addons/base/models/res_company.py` | `odoo19c: odoo/addons/base/models/res_company.py:506-508` | `tests/unit/base/test_res_bank_basemodel.py` |
| `ResCompanyManager.create` | ídem | `odoo19c: odoo/addons/base/models/res_company.py:322` | ídem |

## Consumidores con la forma de Django, medidos al ejecutar el subconjunto (2026-11-30)

Con los dos modelos en `BaseModel`, el subconjunto de consumidores dio 41
fallos. Ninguno es de la unidad nueva: todos vienen de código o pruebas que
hablaban el idioma de Django.

- `account.setup.bank.manual.config` (`AccountSetupBankManualConfig.create`)
  y `BaseDocumentLayout._inverse_account_number` creaban la cuenta con
  `objects.create`, que no pasa por `_sanitize_vals`, y la editaban con
  `save()`. Pasan a `env['res.partner.bank']`:
  - el asistente de banco busca o crea `res.bank` como en `:136-137`;
  - el diseño de documento usa `_find_or_create_bank_account`, como su
    fuente en `:65-77`.
- La extensión de `hr` reemplazaba `_compute_display_name` con un cuerpo
  para una instancia de Django: escribía `str(self)` como nombre. Pasa a
  `overrides` con la forma de la fuente.
- Las pruebas que llaman métodos de clase (`retrieve_acc_type`,
  `get_supported_account_types`, `_search_display_name`), usan
  `write(**kwargs)`, `clean()` u `objects.create` se reescriben sobre el
  recordset, como hace la fuente.

| Símbolo | Archivo | Fuente | Prueba |
|---|---|---|---|
| `ResBank.bic`, `ResBank.phone`, `ResPartnerBank.allow_out_payment`, `ResPartnerBank.bank_bic`, `ResPartnerBank.bank_name`, `ResPartnerBank.clearing_number` | `src/addons/base/models/res_bank.py` | `odoo19c: odoo/addons/base/models/res_bank.py:22-33,90-98` | `tests/unit/base/test_res_bank_basemodel.py` |
| `0163_respartnerbank_basemodel` | `src/addons/base/migrations/0163_respartnerbank_basemodel.py` | `odoo19c: odoo/addons/base/models/res_bank.py:89` | `tests/unit/base/test_res_bank_basemodel.py` |
| `apply_base_iban_extensions` | `addons/base_iban/models/res_partner_bank.py` | `odoo19c: addons/base_iban/models/res_partner_bank.py:88-141` | `tests/unit/base_iban/test_create_write_and_check.py` |
| `_compute_display_name`, `apply_hr_res_partner_bank_extensions` (de `hr`) | `addons/hr/models/res_partner_bank.py` | `odoo19c: addons/hr/models/res_partner_bank.py:51-58` | `tests/unit/hr/test_hr_security_rule_paths.py` |
| `AccountSetupBankManualConfig.create` | `addons/account/wizard/setup_wizards.py` | `odoo19c: addons/account/wizard/setup_wizards.py:126-141` | `tests/unit/account/test_setup_wizards.py` |
| `BaseDocumentLayout._inverse_account_number` | `addons/account/wizard/base_document_layout.py` | `odoo19c: addons/account/wizard/base_document_layout.py:65-77` | `tests/unit/account/test_setup_wizards.py` |

## Dos correcciones medidas al cerrar el subconjunto (2026-11-30)

- **`RecordLoaderMixin.write` guarda en la base de la fila.** La prueba del
  router (`tests/integration/base/test_related_inverse_persistence.py`)
  mostró que el `write` de un `BaseModel` terminaba en un `save()` sin
  `using`, así que un router de Django podía desviar la escritura. La fuente
  escribe siempre en `self.env.cr`. El `save` recibe ahora
  `using=self._state.db or self.env.db_alias`. Con ese cambio, las dos
  clases heredan `TimeStampedModel`, como pedía el punto 1 de este diseño,
  para que `write_date` lea la hora de esa misma base (`SAVE_USING`).
- **`partner` es obligatorio y su política es `cascade`.** La reescritura lo
  había dejado anulable. Ahora se declara `null=False` con el
  `ondelete='cascade'` de la fuente (`:94`): el `ondelete` del puerto se lee
  del vocabulario de la fuente, no del `on_delete` de Django.

| Símbolo | Archivo | Fuente | Prueba |
|---|---|---|---|
| `RecordLoaderMixin.write` | `src/orm/models.py` | `odoo19c: odoo/orm/models.py:4334` | `tests/integration/base/test_related_inverse_persistence.py` |
| `ResPartnerBank.partner` | `src/addons/base/models/res_bank.py` | `odoo19c: odoo/addons/base/models/res_bank.py:94` | `tests/unit/orm/test_related_write_reaches_the_far_end.py` |
