"""``next_by_code`` con empresa ve también la secuencia global.

≙ ``odoo19c: odoo/addons/base/models/ir_sequence.py:287``:
``search([('code', '=', code), ('company_id', 'in', [company_id, False])],
order='company_id')``. La de la empresa gana; sin ella, la global.

Métrica: el texto que devuelve ``next_by_code``.
Ciega a: ``check_access``, que aquí vive en la vista.
"""
import pytest

from addons.base.models import IrSequence, ResCompany
from orm.environments import env, sudo

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _elevated():
    """``create`` comprueba ``check_access('create')`` como la fuente; sin
    usuario en contexto la ACL deniega, así que el módulo corre elevado, el
    mismo ``sudo()`` que ``tests/unit/stock/test_stock_picking.py`` usa."""
    with sudo():
        yield


CODE = 'test.next_by_code.company'


@pytest.fixture
def company():
    return ResCompany.objects.create(name='Secuencias', code='seq-comp')


def _sequence(prefix, company=None):
    return IrSequence.create(dict(
        name=prefix, code=CODE, prefix=prefix, padding=3, company=company))


def test_the_global_sequence_serves_a_company(company):
    _sequence('GLOBAL')
    sequences = env()['ir.sequence'].with_company(company)
    assert sequences.next_by_code(CODE) == 'GLOBAL001'


def test_the_company_sequence_wins_over_the_global(company):
    _sequence('GLOBAL')
    _sequence('OWN', company=company)
    sequences = env()['ir.sequence'].with_company(company)
    assert sequences.next_by_code(CODE) == 'OWN001'


def test_another_company_sequence_is_not_used(company):
    other = ResCompany.objects.create(name='Otra', code='seq-other')
    _sequence('OTHER', company=other)
    sequences = env()['ir.sequence'].with_company(company)
    assert sequences.next_by_code(CODE) is None
