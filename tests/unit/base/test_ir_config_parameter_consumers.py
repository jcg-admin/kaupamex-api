"""Los consumidores de ``ir.config_parameter`` leen por el entorno.

Cada lector de la fuente hace
``self.env['ir.config_parameter'].sudo().get_param(key)``; el puerto lee
``env()['ir.config_parameter'].sudo().get_param(key)``. Estas pruebas fijan
el valor con ``set_param`` y miden que el lector lo devuelva. Diseño:
``designs/basemodel-adoption-ir-config-parameter.md``.

*Métrica:* lo que devuelve cada lector con el parámetro fijado.
*Ciega a:* la lógica de cada consumidor más allá de su lectura del
parámetro, que la cubren sus propias suites.
"""

from datetime import date
from types import SimpleNamespace

import pytest
from django.conf import settings

from addons.account_edi_proxy_client.models.account_edi_proxy_user import (
    AccountEdiProxyUser,
)
from addons.account_peppol.models.res_company import (
    PARAM_EDI_MODE,
    _get_peppol_edi_mode,
)
from addons.authz_passkey.models.auth_passkey_key import (
    PARAM_BASE_URL,
    _base_url,
)
from addons.authz_signup.models import policy
from addons.authz_signup.models.res_partner import (
    PARAM_RESET_VALIDITY_HOURS,
    PARAM_VERIFY_VALIDITY_HOURS,
    _validity_seconds,
)
from addons.authz_signup.models.signup_request import SignupRequest
from addons.authz_totp_mail.models.res_users import (
    PARAM_INVITE_URL,
    get_totp_invite_url,
)
from addons.auto_backup.models import db_backup
from addons.base.models import IrModel
from addons.base.models.res_device import get_session_max_inactivity
from addons.base.models.res_users import ResUsersApikeys
from addons.base_vat.models import res_partner as base_vat_partner
from addons.crm.models.crm_lead import CrmLead
from addons.mail.models import MailAlias, MailAliasDomain
from addons.sale.models import ir_config_parameter as sale_icp
from exceptions import UserError
from orm.environments import env

pytestmark = pytest.mark.django_db


def _set(key, value):
    env()['ir.config_parameter'].sudo().set_param(key, value)


def test_the_iap_params_carry_the_database_uuid():
    """``account_edi_proxy_user.py:157-166``."""
    stub = SimpleNamespace(
        _get_proxy_identification=lambda company, proxy_type: 'ident')
    key = SimpleNamespace(_get_public_key_bytes=lambda encoding: b'pem')
    params = AccountEdiProxyUser._get_iap_params(
        stub, SimpleNamespace(pk=3), 'peppol', key)
    assert params['dbuuid'] == env()['ir.config_parameter'].sudo() \
        .get_param('database.uuid')
    assert params['dbuuid']


def test_the_peppol_edi_mode_falls_back_to_the_parameter():
    """``res_company.py:392-398``: usuario de proxy ≻ parámetro ≻ prod."""
    company = SimpleNamespace(account_peppol_edi_user=None)
    _set(PARAM_EDI_MODE, False)
    assert _get_peppol_edi_mode(company) == 'prod'
    _set(PARAM_EDI_MODE, 'test')
    assert _get_peppol_edi_mode(company) == 'test'


def test_the_passkey_base_url_is_the_configured_one():
    _set(PARAM_BASE_URL, 'https://example.test')
    assert _base_url(request=None) == 'https://example.test'


def test_the_signup_flag_reads_the_parameter():
    _set(policy.PARAM_ALLOW_UNINVITED, '0')
    assert policy._flag(policy.PARAM_ALLOW_UNINVITED) is False
    _set(policy.PARAM_ALLOW_UNINVITED, 'b2c')
    assert policy._flag(policy.PARAM_ALLOW_UNINVITED) is True


def test_the_signup_validity_reads_the_hours_parameter():
    _set(PARAM_RESET_VALIDITY_HOURS, '2')
    _set(PARAM_VERIFY_VALIDITY_HOURS, '3')
    assert _validity_seconds(SignupRequest.TYPE_RESET) == 2 * 3600
    assert _validity_seconds(SignupRequest.TYPE_VERIFY) == 3 * 3600


def test_the_totp_invite_url_reads_the_parameter():
    _set(PARAM_INVITE_URL, False)
    assert get_totp_invite_url() == '/account/security'
    _set(PARAM_INVITE_URL, '/my/security')
    assert get_totp_invite_url() == '/my/security'


def test_the_sftp_failure_sender_uses_the_catchall_domain(monkeypatch):
    """``auto_backup/models/db_backup.py:232-247``."""
    sent = []
    monkeypatch.setattr(
        db_backup, 'dispatch_email', lambda **kw: sent.append(kw))
    _set('mail.catchall.domain', 'example.test')
    backup = SimpleNamespace(host='h', sftp_host='s', sftp_user='u',
                             email_to_notify='ops@example.test')
    db_backup.DbBackup._notify_sftp_failure(backup, RuntimeError('boom'))
    assert sent[0]['from_email'] == 'auto_backup@example.test'


def test_the_vies_update_sends_the_database_uuid(monkeypatch):
    """``base_vat/models/res_partner.py:309-326``."""
    posted = []

    class _Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {'ok': True}

    def _post(url, data, timeout):
        posted.append(data)
        return _Response()

    monkeypatch.setattr(base_vat_partner.requests, 'post', _post)
    partner = SimpleNamespace(
        _get_iap_vies_credentials=lambda: ('ident', 'token'),
        _get_iap_vies_endpoint=lambda: 'https://iap.test')
    assert base_vat_partner._check_vies_update_iap(partner) == {'ok': True}
    assert posted[0]['db_uuid'] == env()['ir.config_parameter'].sudo() \
        .get_param('database.uuid')


def test_the_rule_based_assignment_reads_its_flag():
    """``crm_lead.py:2070-2073``."""
    _set('crm.lead.auto.assignment', False)
    assert CrmLead._is_rule_based_assignment_activated() is False
    _set('crm.lead.auto.assignment', 'True')
    assert CrmLead._is_rule_based_assignment_activated() is True


def test_the_pls_start_date_parses_the_parameter():
    """``crm_lead.py:2635-2644``."""
    _set('crm.pls_start_date', '2024-03-05')
    assert CrmLead._pls_get_safe_start_date() == date(2024, 3, 5)
    _set('crm.pls_start_date', 'not-a-date')
    assert CrmLead._pls_get_safe_start_date() is False


def test_the_allowed_catchall_domains_restrict_local_aliases():
    """``mail_alias_domain.py:202-252``: con
    ``mail.catchall.domain.allowed`` fijado, un alias local sólo casa en un
    dominio permitido."""
    model = IrModel.objects.create(
        model='test.alias.target', name='test.alias.target')
    MailAliasDomain.objects.create(name='example.com')
    MailAlias.objects.create(
        alias_name='sales', alias_model=model, alias_incoming_local=True)
    emails = ['sales@allowed.test', 'sales@other.test']
    _set('mail.catchall.domain.allowed', 'allowed.test')
    assert MailAliasDomain._find_aliases(emails) == ['sales@allowed.test']
    _set('mail.catchall.domain.allowed', False)
    assert MailAliasDomain._find_aliases(emails) == emails


def test_the_programmatic_key_limit_reads_the_parameter():
    """``res_users.py:1634-1684``: con el límite en 0 se rehúsa antes de
    comprobar la credencial."""
    _set('base.programmatic_api_keys_limit', '0')
    with pytest.raises(UserError):
        ResUsersApikeys._generate_checked('x' * 40, 'rpc', 'key', None)


def test_the_session_lifetime_reads_the_parameter():
    """``odoo/http.py:452-462``: un valor no numérico cae al respaldo."""
    _set('sessions.max_inactivity_seconds', '120')
    assert get_session_max_inactivity() == 120
    _set('sessions.max_inactivity_seconds', 'not-a-number')
    assert get_session_max_inactivity() == settings.SESSION_COOKIE_AGE


def test_the_sale_crons_follow_their_parameter(monkeypatch):
    """``sale/models/ir_config_parameter.py:12-37``: crear, escribir y borrar
    el parámetro sincroniza el ``active`` de su tarea, sobre el recordset."""
    cron = SimpleNamespace(active=None, save=lambda update_fields: None)
    monkeypatch.setattr(sale_icp, '_resolve_cron', lambda xmlid: cron)
    _set('sale.async_emails', 'True')
    assert cron.active is True
    _set('sale.async_emails', 'False')
    assert cron.active is False
    _set('sale.async_emails', 'True')
    _set('sale.async_emails', False)
    assert cron.active is False
