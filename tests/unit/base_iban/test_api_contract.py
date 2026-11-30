"""El vocabulario de ``acc_type`` crece con los addons instalados.

``acc_type`` es un ``Selection`` calculado cuya ``selection`` es un invocable
sobre el recordset: ``lambda x: x.env['res.partner.bank']
.get_supported_account_types()`` (``odoo19c: odoo/addons/base/models/
res_bank.py:89``). ``base`` aporta ``bank``, ``base_iban`` encadena ``iban``
sobre ``_get_supported_account_types`` (``base_iban:91-95``), y un addon que
llegue después puede aportar el suyo.

Estos casos fijan que el vocabulario publicado —``fields_get``, lo que lee
quien construye un formulario o un contrato— se resuelve en cada lectura y no
se congela al importar. Sustituyen a los que medían el cruce del ``choices``
invocable de la columna ``acc_type`` a DRF: la columna se retiró al adoptar
``BaseModel`` (``designs/basemodel-adoption-res-bank.md``).
"""

import pytest

from addons.base.models.res_bank import ResPartnerBank
from orm.environments import env, sudo
from orm.method_chain import chain_method, extend_list

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _elevated():
    with sudo():
        yield


@pytest.fixture
def restored_account_types():
    """Deja ``_get_supported_account_types`` como estaba: encadenar muta
    estado global del proceso."""
    original = ResPartnerBank.__dict__.get('_get_supported_account_types')
    yield
    if original is None:
        ResPartnerBank.__dict__.pop('_get_supported_account_types', None)
    else:
        setattr(ResPartnerBank, '_get_supported_account_types', original)


def _published():
    description = env()['res.partner.bank'].fields_get(['acc_type'])
    return [code for code, _label in description['acc_type']['selection']]


def test_the_published_vocabulary_is_what_the_chain_declares():
    """Con ``base_iban`` instalado, ``iban`` está en lo publicado."""
    accounts = env()['res.partner.bank']
    expected = [code for code, _label
                in accounts.get_supported_account_types()]
    assert _published() == expected
    assert 'iban' in expected


def test_a_type_chained_later_reaches_the_published_vocabulary(
        restored_account_types):
    """Un addon que llegue después entra sin tocar la declaración."""

    def extra_types(self):
        return [('clabe', 'CLABE')]

    chain_method(ResPartnerBank, '_get_supported_account_types',
                 extra_types, combine=extend_list)

    assert 'clabe' in _published()
