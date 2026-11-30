"""``res.bank`` y ``res.partner.bank`` son ``BaseModel``.

≙ ``odoo19c: odoo/addons/base/models/res_bank.py:16-222``. Diseño:
``designs/basemodel-adoption-res-bank.md``.

Cada caso cita el tramo de la fuente que mide. Las cuentas se crean con
``create`` del recordset, que es la única entrada de la fuente; un
``objects.create`` de Django no pasaría por ``_sanitize_vals``.
"""

import pytest

from django.contrib.auth import get_user_model

from addons.base.models import ResBank, ResCompany, ResPartner, ResPartnerBank
from exceptions import UserError
from orm.environments import env, sudo, user_scope
from orm.models import BaseModel

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


@pytest.fixture(autouse=True)
def _as_superuser():
    """La fuente siempre tiene ``env.user``: el entorno ambiente actúa como
    un usuario real, elevado. Se fija en el ambiente y no en un
    ``Environment(uid=...)`` porque ``create`` es de clase y hoy devuelve los
    registros en el entorno ambiente (sucesor
    ``create-returns-caller-env-0397``)."""
    with sudo():
        uid = get_user_model().objects.create_user(
            login='res-bank@kaupamex.mx', password='Pw123456!').pk
        with user_scope(uid):
            yield


def _env():
    return env()


@pytest.fixture
def holder():
    return ResPartner.objects.create(name='Titular Banco', is_company=True)


def _account(holder, number='ES91 2100 0418 45', **extra):
    return _env()['res.partner.bank'].create(
        [{'acc_number': number, 'partner_id': holder.pk, **extra}])


def test_both_models_are_basemodels():
    """``class ResBank(models.Model)`` (``:16``) y
    ``class ResPartnerBank(models.Model)`` (``:73``)."""
    assert issubclass(ResBank, BaseModel)
    assert issubclass(ResPartnerBank, BaseModel)


def test_create_and_write_upper_the_bic():
    """``ResBank.create`` y ``ResBank.write`` (``:50-60``)."""
    bank = _env()['res.bank'].create([{'name': 'Banco', 'bic': 'bbvamx'}])
    assert bank.bic == 'BBVAMX'
    bank.write({'bic': 'bnmxmx'})
    assert bank.bic == 'BNMXMX'


def test_the_bank_display_name_carries_the_bic():
    """``ResBank._compute_display_name`` (``:35-39``)."""
    bank = _env()['res.bank'].create([{'name': 'Banco', 'bic': 'BIC1'}])
    assert bank.display_name == 'Banco - BIC1'


def test_create_sanitizes_the_number(holder):
    """``_sanitize_vals`` en ``create`` (``:149-158``) y el compute de
    ``:111-114``."""
    account = _account(holder)
    assert account.sanitized_acc_number == 'ES912100041845'


def test_writing_the_sanitized_number_writes_the_number(holder):
    """``_sanitize_vals`` (``:150-151``): no se escribe el saneado
    directamente; pasa a ``acc_number``."""
    account = _account(holder)
    account.write({'sanitized_acc_number': 'mx 02 0018'})
    assert account.acc_number == 'mx 02 0018'
    assert account.sanitized_acc_number == 'MX020018'


def test_the_number_is_searched_sanitized(holder):
    """``_search_acc_number`` (``:116-121``)."""
    account = _account(holder)
    found = _env()['res.partner.bank'].search(
        [('acc_number', '=', 'es91-2100-0418-45')])
    assert found == account


def test_the_holder_name_comes_from_the_partner(holder):
    """``_compute_account_holder_name`` (``:128-131``)."""
    assert _account(holder).acc_holder_name == 'Titular Banco'


def test_the_account_type_is_computed(holder):
    """``_compute_acc_type`` (``:123-126``) con ``retrieve_acc_type``
    (``:133-137``)."""
    assert _account(holder, number='0001234567').acc_type == 'bank'


def test_the_account_display_name_names_the_bank(holder):
    """``ResPartnerBank._compute_display_name`` (``:139-142``)."""
    bank = _env()['res.bank'].create([{'name': 'Banorte'}])
    account = _account(holder, number='111', bank_id=bank.id)
    assert account.display_name == '111 - Banorte'
    assert _account(holder, number='222').display_name == '222'


def test_the_color_follows_outgoing_payments(holder):
    """``_compute_color`` (``:144-147``)."""
    assert _account(holder, number='1').color == 1
    assert _account(holder, number='2', allow_out_payment=True).color == 10


def test_unlink_archives_the_account(holder):
    """``unlink`` (``:174-180``) archiva en vez de borrar."""
    account = _account(holder)
    assert account.unlink() is True
    kept = _env()['res.partner.bank'].with_context(
        active_test=False).browse(account.id)
    assert kept.exists()
    assert kept.active is False


def test_archive_bank_asks_for_a_reload(holder):
    """``action_archive_bank`` (``:165-172``)."""
    account = _account(holder)
    assert account.action_archive_bank() == {
        'type': 'ir.actions.client', 'tag': 'reload'}
    assert account.active is False


def test_the_user_can_trust_the_account(holder):
    """``_user_can_trust`` (``:182-184``)."""
    assert _account(holder)._user_can_trust() is True


def test_find_or_create_creates_then_finds(holder):
    """``_find_or_create_bank_account`` (``:186-222``)."""
    accounts = _env()['res.partner.bank']
    company = ResCompany.objects.create(name='Empresa de la cuenta')
    created = accounts._find_or_create_bank_account('333', holder, company)
    assert created.acc_number == '333'
    again = accounts._find_or_create_bank_account('333', holder, company)
    assert again == created


def test_find_or_create_refuses_a_company_partner():
    """``_find_or_create_bank_account`` (``:208-213``): no crea la cuenta de
    una empresa propia sin ``allow_company_account_creation``."""
    company = ResCompany.objects.create(name='Empresa propia')
    with pytest.raises(UserError):
        _env()['res.partner.bank']._find_or_create_bank_account(
            '444', company.partner, company)
