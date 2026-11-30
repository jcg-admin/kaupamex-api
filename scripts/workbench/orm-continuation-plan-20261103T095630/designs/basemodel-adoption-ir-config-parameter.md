# Adoptar BaseModel en ir.config_parameter

Unidad `basemodel-adoption-ir-config-parameter-0397` (TASK-API-0397).
Fuente: `odoo19c: odoo/addons/base/models/ir_config_parameter.py` (125 líneas).
Puerto: `src/addons/base/models/ir_config_parameter.py`, clase `SystemParameter`.

## Contrato de la fuente (por símbolo)

| Símbolo | Fuente | Contrato |
|---|---|---|
| `_default_parameters` | `:18-25` | dict clave → callable; pertenecer protege contra borrar/renombrar |
| `init` | `:45` | `with_context(prefetch_fields=False)`; por clave `self.sudo().search([('key','=',key)])` y `params.set_param(key, func())` si `force or not params` |
| `get_param` | `:60` | `@api.model`; `self.browse().check_access('read')`; `return self._get_param(key) or default`, `default=False` |
| `_get_param` | `:73` | `@api.model @ormcache('key', cache='stable')`; `flush_model(['key','value'])` y SQL directo |
| `set_param` | `:82` | `@api.model`; `search` + `write`/`unlink`/`create`; devuelve el valor previo o `False` |
| `create` | `:106` | `@api.model_create_multi`; `clear_cache('stable')` y super |
| `write` | `:110` | rechaza renombrar una clave protegida (`self.mapped('key')`); `clear_cache('stable')` |
| `unlink` | `:118` | `clear_cache('stable')` y super |
| `unlink_default_parameters` | `:123` | `@api.ondelete(at_uninstall=False)`; `ValidationError` por clave protegida |

ACL: `access_ir_config_parameter_system` sólo `group_system`
(`odoo19c: odoo/addons/base/security/ir.model.access.csv:118`), ya portada en
`src/addons/base/security/ir_model_access.py:553`. Por eso los consumidores de
la fuente leen con `env['ir.config_parameter'].sudo().get_param(...)`
(p. ej. `base_geolocalize/models/base_geocoder.py:13,34`,
`digest/models/res_users.py:13-14`).

## Medido en el puerto (2026-11-30, recorrido AST de llamadas `SystemParameter.<m>(...)`)

| Método | `addons/` | `src/addons/` | `tests/` |
|---|---|---|---|
| `get_param` | 60 | 9 | 45 |
| `set_param` | 4 | 2 | 71 |
| `seed`/`init` | 0 | 0 | 12 |
| `create` | 0 | 0 | 2 |

- Llamadas con `using=`: **0** fuera del propio archivo.
- `get_param` sin `default`: 72 (29 de producción). La fuente devuelve
  `False`, el puerto `None`. Leídas las 29: sólo dos están cerca de un
  `is None` (`base_geocoder.py:166`, `digest/models/signals.py:67`), y en las
  dos el `is None` mide otra variable; el parámetro se prueba por verdad. El
  cambio a `False` no altera producción. Los tests que afirman `is None`
  se adaptan.
- `env()['ir.config_parameter']` ya aparece en `src/tools/misc.py:256`
  (`hmac`) y `tests/unit/tools/test_hmac_contract.py:32` **sin** `sudo()`.
  La fuente tampoco lo lleva (`odoo19c: odoo/tools/misc.py:1793`): el
  privilegio lo pone quien llama, que pasa `self.env(su=True)` (11 de 15
  llamadas en `odoo19c`, más `env_sudo`). `hmac` se deja como la fuente; lo
  que se mide al implementar es que los llamadores de `hmac`,
  `hash_sign` y `verify_hash_signed` del puerto pasen un entorno `su`
  (`misc.py:2081` ya lo hace; `addons/website/tools.py:222` pasa `env_sudo`).
- La migración `0094_seed_default_parameters.py` escribe sobre el modelo
  histórico y sólo importa el dict; no le afecta la adopción.

## Diseño

1. `class SystemParameter(models.BaseModel, RecordLoaderMixin)` (en ese orden: el inverso no tiene MRO consistente), igual que
   `AccountAnalyticPlan(models.BaseModel, models.RecordLoaderMixin)`.
2. `get_param`, `_get_param`, `set_param`, `init` pasan a métodos de instancia
   (`@api.model`) sin `using`: la base es la de `self.env`.
   - `get_param(self, key, default=False)` con `self.browse().check_access('read')`.
   - `_get_param` con `self.flush_model(['key', 'value'])` y
     `self.env.execute_query(SQL('SELECT value FROM %s WHERE key = %s', SQL.identifier(self._table), key))`.
     Se elimina la nota H-CFG-IMPL-04 («Django no tiene esa restricción»):
     se porta el cuerpo de la fuente.
   - `set_param` con `search`/`write`/`unlink`/`create` y retorno `False`.
   - `init(self, force=False)` con el cuerpo de la fuente; `seed = init`
     se conserva para sus 9 llamadores de test.
3. `create`/`write`/`unlink` de BaseModel con `self.env.registry.clear_cache('stable')`;
   `write` usa `self.mapped('key')`. `unlink_default_parameters` lleva
   `@api.ondelete(at_uninstall=False)`. Se retiran `save`/`delete`; se
   conserva la señal `post_delete` para el `QuerySet.delete()` de Django.
4. `_DEFAULT_PARAMETERS` pasa a `_default_parameters` (nombre de la fuente);
   sus importadores (`__init__.py`, `0094`, `authz_password_policy/data.py`)
   se actualizan.
5. Consumidores de producción (75 llamadas) → `env()['ir.config_parameter'].sudo().get_param(...)` /
   `.set_param(...)`, la forma de la fuente. Tests: el mismo acceso.

## Consumidores tocados, por símbolo

La lectura pasa de `SystemParameter.get_param(...)` a
`env()['ir.config_parameter'].sudo().get_param(...)`, la forma de cada
consumidor en la fuente (`self.env['ir.config_parameter'].sudo()`). Cada fila
nombra el símbolo cambiado, su contraparte en `odoo19c` (rango del `def`) y
la prueba que lo ejerce. Las de clase E no tienen espejo en la referencia.

Cuatro de estos símbolos se portaron sin el guion bajo de la fuente y lo
recuperan en este pase, con sus llamadores
(`porte-completo-no-parcial.md`, «El guion bajo se porta»):
`_get_{weight,length,volume}_uom_id_from_ir_config_parameter`,
`_get_{weight,length,volume}_uom_name_from_ir_config_parameter`
(`product_template.py:354-402`), `_get_default_{length,weight}_uom`
(`stock_package_type.py:12-16`) y `_find_aliases`
(`mail_alias_domain.py:202-252`).

Pruebas nuevas, porque estos lectores no tenían ninguna:
`tests/unit/base/test_ir_config_parameter_consumers.py`,
`tests/integration/product/test_product_template_uom_from_param.py` y
`tests/unit/account_edi_ubl_cii/test_ubl_custom_templates_param.py`; la del
modelo es `tests/unit/base/test_ir_config_parameter_basemodel.py`.

| Símbolo | Archivo | Fuente | Prueba |
|---|---|---|---|
| `AccountEdiProxyUser._get_iap_params` | `addons/account_edi_proxy_client/models/account_edi_proxy_user.py` | `odoo19c: addons/account_edi_proxy_client/models/account_edi_proxy_user.py:157-166` | `tests/unit/base/test_ir_config_parameter_consumers.py` |
| `_render_qweb_pdf_prepare_streams` | `addons/account_edi_ubl_cii/models/ir_actions_report.py` | `odoo19c: addons/account_edi_ubl_cii/models/ir_actions_report.py:9-30` | `tests/unit/account_edi_ubl_cii/test_ubl_custom_templates_param.py` |
| `_get_peppol_edi_mode` | `addons/account_peppol/models/res_company.py` | `odoo19c: addons/account_peppol/models/res_company.py:392-398` | `tests/unit/base/test_ir_config_parameter_consumers.py` |
| `CompanyLdap._connect` | `addons/authz_ldap/models/res_company_ldap.py` | `sin espejo (clase E)` | `tests/integration/authz_ldap/test_authz_ldap.py` |
| `_auth_oauth_rpc` | `addons/authz_oauth/models/res_users.py` | `sin espejo (clase E)` | `tests/integration/authz_oauth/test_authz_oauth.py` |
| `_base_url` | `addons/authz_passkey/models/auth_passkey_key.py` | `sin espejo (clase E)` | `tests/unit/base/test_ir_config_parameter_consumers.py` |
| `_flag` | `addons/authz_signup/models/policy.py` | `sin espejo (clase E)` | `tests/unit/base/test_ir_config_parameter_consumers.py` |
| `_validity_seconds` | `addons/authz_signup/models/res_partner.py` | `sin espejo (clase E)` | `tests/unit/base/test_ir_config_parameter_consumers.py` |
| `_action_reset_password` | `addons/authz_signup/models/res_users.py` | `sin espejo (clase E)` | `tests/integration/authz_signup/test_signup_token.py` |
| `send_verification_email` | `addons/authz_signup/models/res_users.py` | `sin espejo (clase E)` | `tests/integration/authz_signup/test_verify_email.py` |
| `get_totp_invite_url` | `addons/authz_totp_mail/models/res_users.py` | `sin espejo (clase E)` | `tests/unit/base/test_ir_config_parameter_consumers.py` |
| `totp_mail_policy_applies` | `addons/authz_totp_mail/models/res_users.py` | `sin espejo (clase E)` | `tests/unit/authz_totp/test_res_users.py` |
| `DbBackup._notify_sftp_failure` | `addons/auto_backup/models/db_backup.py` | `sin espejo (clase E)` | `tests/unit/base/test_ir_config_parameter_consumers.py` |
| `notify_backup_failed` | `addons/auto_backup/models/db_backup.py` | `sin espejo (clase E)` | `tests/integration/auto_backup/test_backups.py` |
| `BaseGeocoder._get_provider` | `addons/base_geolocalize/models/base_geocoder.py` | `odoo19c: addons/base_geolocalize/models/base_geocoder.py:33-39` | `tests/unit/base_geolocalize/test_base_geolocalize.py` |
| `get_google_map_api_key` | `addons/base_geolocalize/models/base_geocoder.py` | `odoo19c: addons/base_geolocalize/models/base_geocoder.py:12-13` | `tests/unit/base_geolocalize/test_googlemap_and_reverse.py` |
| `IrHttp.session_info` | `addons/base_setup/models/ir_http.py` | `odoo19c: addons/base_setup/models/ir_http.py:9-13` | `tests/unit/base_setup/test_extensions.py` |
| `_check_vies_iap` | `addons/base_vat/models/res_partner.py` | `odoo19c: addons/base_vat/models/res_partner.py:267-293` | `tests/unit/base_vat/test_vies_and_iap.py` |
| `_check_vies_update_iap` | `addons/base_vat/models/res_partner.py` | `odoo19c: addons/base_vat/models/res_partner.py:309-326` | `tests/unit/base/test_ir_config_parameter_consumers.py` |
| `_get_iap_vies_credentials` | `addons/base_vat/models/res_partner.py` | `odoo19c: addons/base_vat/models/res_partner.py:221-256` | `tests/unit/base_vat/test_vies_and_iap.py` |
| `_get_iap_vies_endpoint` | `addons/base_vat/models/res_partner.py` | `odoo19c: addons/base_vat/models/res_partner.py:259-265` | `tests/unit/base_vat/test_vies_and_iap.py` |
| `BusMessage._gc_messages` | `addons/bus/models/bus.py` | `odoo19c: addons/bus/models/bus.py:97-107` | `tests/unit/bus/test_bus.py` |
| `CrmLead._is_rule_based_assignment_activated` | `addons/crm/models/crm_lead.py` | `odoo19c: addons/crm/models/crm_lead.py:2070-2073` | `tests/unit/base/test_ir_config_parameter_consumers.py` |
| `CrmLead._pls_get_safe_fields` | `addons/crm/models/crm_lead.py` | `odoo19c: addons/crm/models/crm_lead.py:2646-2654` | `tests/unit/crm/test_crm_recordset_readers.py` |
| `CrmLead._pls_get_safe_start_date` | `addons/crm/models/crm_lead.py` | `odoo19c: addons/crm/models/crm_lead.py:2635-2644` | `tests/unit/base/test_ir_config_parameter_consumers.py` |
| `_allocate_leads` | `addons/crm/models/crm_team.py` | `odoo19c: addons/crm/models/crm_team.py:323-496` | `tests/unit/crm/test_crm_team_recordset_readers.py` |
| `auto_subscribe_new_user_to_default_digest` | `addons/digest/models/signals.py` | `sin espejo (clase E)` | `tests/unit/digest/test_digest_signals.py` |
| `MailAliasDomain._find_aliases` | `addons/mail/models/mail_alias_domain.py` | `odoo19c: addons/mail/models/mail_alias_domain.py:202-252` | `tests/unit/base/test_ir_config_parameter_consumers.py` |
| `ProductTemplate._get_length_uom_id_from_ir_config_parameter` | `addons/product/models/product_template.py` | `odoo19c: addons/product/models/product_template.py:367-377` | `tests/integration/product/test_product_template_uom_from_param.py` |
| `ProductTemplate._get_length_uom_name_from_ir_config_parameter` | `addons/product/models/product_template.py` | `odoo19c: addons/product/models/product_template.py:397-398` | `tests/integration/product/test_product_template_uom_from_param.py` |
| `ProductTemplate._get_volume_uom_id_from_ir_config_parameter` | `addons/product/models/product_template.py` | `odoo19c: addons/product/models/product_template.py:380-390` | `tests/integration/product/test_product_template_uom_from_param.py` |
| `ProductTemplate._get_volume_uom_name_from_ir_config_parameter` | `addons/product/models/product_template.py` | `odoo19c: addons/product/models/product_template.py:401-402` | `tests/integration/product/test_product_template_uom_from_param.py` |
| `ProductTemplate._get_weight_uom_id_from_ir_config_parameter` | `addons/product/models/product_template.py` | `odoo19c: addons/product/models/product_template.py:354-364` | `tests/integration/product/test_product_template_uom_from_param.py` |
| `ProductTemplate._get_weight_uom_name_from_ir_config_parameter` | `addons/product/models/product_template.py` | `odoo19c: addons/product/models/product_template.py:393-394` | `tests/integration/product/test_product_template_uom_from_param.py` |
| `_adjust_uom_quantities` | `addons/stock/models/product.py` | `odoo19c: addons/stock/models/product.py:1381-1393` | `tests/integration/sale/test_stock_product_surface.py` |
| `StockPackageType._get_default_length_uom` | `addons/stock/models/stock_package_type.py` | `odoo19c: addons/stock/models/stock_package_type.py:12-13` | `tests/integration/product/test_product_template_uom_from_param.py` |
| `StockPackageType._get_default_weight_uom` | `addons/stock/models/stock_package_type.py` | `odoo19c: addons/stock/models/stock_package_type.py:15-16` | `tests/integration/product/test_product_template_uom_from_param.py` |
| `StockPackageType.length_uom_name` | `addons/stock/models/stock_package_type.py` | `odoo19c: addons/stock/models/stock_package_type.py:81-83` | `tests/integration/product/test_product_template_uom_from_param.py` |
| `StockPackageType.weight_uom_name` | `addons/stock/models/stock_package_type.py` | `odoo19c: addons/stock/models/stock_package_type.py:85-87` | `tests/integration/product/test_product_template_uom_from_param.py` |
| `StockStorageCategory.weight_uom_name` | `addons/stock/models/stock_storage_category.py` | `odoo19c: addons/stock/models/stock_storage_category.py:36-37` | `tests/integration/product/test_product_template_uom_from_param.py` |
| `Website._api_rpc` | `addons/website/models/website.py` | `odoo19c: addons/website/models/website.py:486-490` | `tests/unit/website/test_website_configurator.py` |
| `Website._get_plausible_script_url` | `addons/website/models/website.py` | `odoo19c: addons/website/models/website.py:1256-1260` | `tests/unit/website/test_website_b6.py` |
| `Website._get_plausible_server` | `addons/website/models/website.py` | `odoo19c: addons/website/models/website.py:1262-1266` | `tests/unit/website/test_website_b6.py` |
| `IrActionsReport._build_wkhtmltopdf_args` | `src/addons/base/models/ir_actions_report.py` | `odoo19c: odoo/addons/base/models/ir_actions_report.py:302-381` | `tests/unit/base/test_ir_actions_report_paper_args.py` |
| `IrActionsReport._get_report_url` | `src/addons/base/models/ir_actions_report.py` | `odoo19c: odoo/addons/base/models/ir_actions_report.py:297-299` | `tests/unit/base/test_ir_actions_report_block_b.py` |
| `IrActionsReport._render_template` | `src/addons/base/models/ir_actions_report.py` | `odoo19c: odoo/addons/base/models/ir_actions_report.py:769-789` | `tests/integration/base/test_report_engine.py` |
| `BaseEnableProfilingWizard.submit` | `src/addons/base/models/ir_profile.py` | `odoo19c: odoo/addons/base/models/ir_profile.py:249-251` | `tests/unit/base/test_ir_profile_basemodel.py` |

### Ligaduras indirectas que el primer censo no vio

El censo de arriba buscaba el nombre `SystemParameter`; diez consumidores
ligaban la clase por otra vía y llamaban `get_param`/`set_param` sobre ella:
`apps.get_model('base', 'SystemParameter')` (siete) y
`model_by_name('ir.config_parameter')` (tres en `html_editor`). Con los
métodos de instancia esa llamada se rompe, así que cada ligadura pasa a
`env()['ir.config_parameter'].sudo()`. Medido después: ninguna otra
ligadura llama `get_param`/`set_param`; las dos de
`account_payment/data` y `analytic/data` usan sólo `.objects` sobre el
modelo histórico y no cambian.

| Símbolo | Archivo | Fuente | Prueba |
|---|---|---|---|
| `ResUsers._on_login_cooldown` | `src/addons/base/models/res_users.py` | `odoo19c: odoo/addons/base/models/res_users.py:1283-1307` | `tests/unit/base/test_res_users_login_cooldown.py` |
| `ResUsers.authenticate` | `src/addons/base/models/res_users.py` | `odoo19c: odoo/addons/base/models/res_users.py:784-811` | `tests/integration/authz_totp/test_totp_login.py` |
| `_ResUsersApikeysBase._generate_checked` | `src/addons/base/models/res_users.py` | `odoo19c: odoo/addons/base/models/res_users.py:1634-1683` | `tests/unit/base/test_ir_config_parameter_consumers.py` |
| `get_session_max_inactivity` | `src/addons/base/models/res_device.py` | `odoo19c: odoo/http.py:452-462` | `tests/unit/base/test_ir_config_parameter_consumers.py` |
| `AuthTotpDevice._get_trusted_device_age` | `addons/authz_totp/models/auth_totp.py` | sin espejo (clase E) | `tests/unit/authz_totp/test_auth_totp.py` |
| `BaseUrlMixin.get_base_url` | `src/orm/models.py` | `odoo19c: odoo/orm/models.py:3985-3995` | `tests/unit/base/test_ir_actions_report_block_b.py` |

`get_base_url` toma además el cuerpo de la fuente: su docstring decía que
el `sudo()` sobraba porque `get_param` era un `classmethod`, y que el
puerto alcanzaba el modelo con `registry.model_by_name`; las dos notas
dejan de ser ciertas y se retiran.

El gate `f2-e14d62ec` también destapó `BaseModel._read_group_select`
llamando `self.env['res.currency.rate']()` (corregido en `662d0490`); se
midió que ninguna expresión así queda para `ir.config_parameter`.

### Lo que la primera ejecución de las pruebas obligó a ajustar

Medido al ejecutar el subconjunto derivado sobre la base de QA:

- **`_table`.** `_init_model_class_attributes` deriva `_table` del `_name`
  (`ir_config_parameter`) y la tabla real sigue siendo `system_parameter`;
  el SQL de `_get_param` fallaba con `UndefinedTable`. Se declara
  `_table = 'system_parameter'`, como ya hacen los modelos cuya tabla no
  sale del nombre (`ir_actions.py:601`), mientras dure el sucesor de
  clase y tabla.
- **`init` sigue siendo de clase.** `Registry.init_models` llama
  `model.init(using=...)` sobre cada modelo y `BaseModel.init` de este
  árbol es `classmethod(cls, using=None)`. Se conserva esa firma y el
  cuerpo de la fuente corre sobre el recordset del entorno del registro.
- **`search` y `create` son de clase y leen los canales.** El `sudo()`
  de un recordset no les llega, así que `set_param` e `init` corren su
  cuerpo dentro de `self.env` / `self.sudo().env`. El arreglo general es
  el sucesor `create-returns-caller-env-0397`; este tramo depende de él
  para retirar esos `with`.
- **La extensión de `sale`** (`odoo19c: addons/sale/models/ir_config_parameter.py:12-45`)
  recibía una lista de instancias y `using`; ahora recibe el recordset,
  como la fuente: `_sale_sync_linked_crons` filtra con `filtered` y se
  retiran `_as_iterable` y `using`. Prueba:
  `tests/unit/base/test_ir_config_parameter_consumers.py`
  (`test_the_sale_crons_follow_their_parameter`).
- **Pruebas adaptadas a la API de la fuente.** Las que llamaban `save()`
  o `delete()` de Django para medir las guardas ahora llaman `write` y
  `unlink` sobre un recordset `sudo` (la fuente no tiene otra vía); las
  que leían `__func__` de los antiguos `classmethod` leen el decorador
  del método; `str(registro)` pasa a `display_name`, que es lo que
  `_rec_name = 'key'` declara. La prueba de la siembra retira las claves
  con `_raw_delete`, porque la guarda protege justo esas claves.

| Símbolo | Archivo | Fuente | Prueba |
|---|---|---|---|
| `_sale_sync_linked_crons` | `addons/sale/models/ir_config_parameter.py` | `odoo19c: addons/sale/models/ir_config_parameter.py:27-37` | `tests/unit/base/test_ir_config_parameter_consumers.py` |
| `_generate_webhook_token` | `addons/account_peppol/models/account_edi_proxy_user.py` | `odoo19c: addons/account_peppol/models/account_edi_proxy_user.py:586-590` | `tests/unit/account_peppol/test_webhook_token.py` |
| `_get_user_from_token` | `addons/account_peppol/models/account_edi_proxy_user.py` | `odoo19c: addons/account_peppol/models/account_edi_proxy_user.py:592-606` | `tests/unit/account_peppol/test_webhook_token.py` |
| `_coerce` | `addons/base_setup/models/res_config_settings.py` | `odoo19c: odoo/addons/base/models/res_config.py:238-296` | `tests/unit/base_setup/test_res_config_settings.py` |
| `_get_totp_mail_key` | `addons/authz_totp_mail/models/res_users.py` | `odoo19c: addons/auth_totp_mail/models/res_users.py:158-160` | `tests/integration/authz_totp/test_rate_limit.py` |

Las dos de `account_peppol` firman y verifican con `self.sudo().env`
(`:589`, `:595`): `hmac` lee `database.secret` sin `sudo()`
(`odoo19c: odoo/tools/misc.py:1793`), y desde la adopción esa lectura pasa
por `check_access('read')`. El puerto pasa `env()(su=True)`; las pruebas
verifican el token con el mismo entorno. `_get_totp_mail_key` deriva la
clave del código por correo con `hmac(self.env(su=True), ...)` (`:160`), y el
puerto pasa también `env()(su=True)`; F2 lo encontró después de la primera
confirmación. `_coerce` trata `False` como
ausente porque `get_param` devuelve ahora el `default` de la fuente
(`False`) en vez de `None` (`res_config.py:267`).

### Lo que la admisión de estilo obligó a mover

`check_python_style_increment.py` incluye en la huella de cada diagnóstico el
índice de cada ancestro en su padre (`syntax_context`). Añadir o quitar una
sentencia de nivel de módulo cambia el índice de todas las siguientes, así
que una supresión o una deuda de estilo heredada más abajo pasa a contar
como nueva. Se resolvió sin tocar supresiones:

- `base_geocoder.py`: se retira `import urllib.error`, sin uso (lo carga
  `urllib.request`), y el número de sentencias no cambia;
- `tests/conftest.py`: conserva el import de `SystemParameter` y lo usa en
  `_config_parameters_seed`;
- `stock/models/product.py` y dos pruebas de `mail`: `env` se añade a su
  `from orm.environments import ...` existente;
- `res_company_ldap.py`, `test_base_geolocalize.py`: se corrigen sus líneas
  largas heredadas, ahora desplazadas.

## Prosa heredada que se corrige

- La cabecera cita `scratchpad/odoo19x/…` y `odoo18/extracted/…`: rutas
  inexistentes. Pasa a `odoo19c:` con las líneas de arriba.
- «Django no tiene esa restricción, así que se usa el ORM normal»: se retira;
  se porta el SQL de la fuente.
- «`get_param` … `classmethod`»: deja de ser cierto.

## Sucesores (no se cierran en esta unidad; se registran en el plan)

- `ir-config-parameter-class-and-table-0397`: la clase de la fuente es
  `IrConfig_Parameter` y su tabla `ir_config_parameter`; el puerto usa
  `SystemParameter` / `system_parameter` (88 usos de `.objects`, migraciones
  históricas con `apps.get_model('base', 'SystemParameter')`). Necesita
  `RenameModel` + `AlterModelTable`, y se mide su alcance aparte.
- `_key_uniq` como `models.Constraint` en `Meta.constraints` va con la tarea
  de objetos de tabla en curso (`_table_objects`).

## Verificación

- `tests/unit/base/test_system_parameter.py`, `test_ir_config_parameter.py`,
  `test_default_parameters_seed.py`, `test_login_procedure.py`,
  `tests/unit/tools/test_hmac_contract.py` y el subconjunto derivado de los
  consumidores tocados.
- Control de anulación: retirar `check_access('read')` hace caer el test
  nuevo de un usuario sin `group_system`, y sólo ése.
