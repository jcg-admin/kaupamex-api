"""``env.company`` y ``env.companies`` leen ``allowed_company_ids``.

≙ ``odoo19c: odoo/orm/environments.py:215-283``. Diseño:
``designs/environment-companies-from-context.md``.
"""

import pytest

from addons.base.models.res_company import ResCompany
from exceptions import AccessError
from orm.environments import Environment, company_scope, sudo
from orm.utils import SUPERUSER_ID

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


@pytest.fixture
def companies():
    return [ResCompany.objects.create(name=f'Ctx {n}', code=f'ctx-{n}')
            for n in range(2)]


def test_company_is_the_first_allowed_company(companies):
    """``return self['res.company'].browse(company_ids[0])`` (``:242``)."""
    first, second = companies
    with sudo():
        env = Environment(
            uid=SUPERUSER_ID,
            context={'allowed_company_ids': [second.id, first.id]})
        assert env.company.pk == second.id
        assert env.company_id == second.id


def test_companies_are_all_the_allowed_companies(companies):
    """``return self['res.company'].browse(company_ids)`` (``:272``)."""
    first, second = companies
    with sudo():
        env = Environment(
            uid=SUPERUSER_ID,
            context={'allowed_company_ids': [second.id, first.id]})
        assert {c.pk for c in env.companies} == {first.id, second.id}


def test_with_company_reaches_env_company(companies):
    """``with_company`` sólo escribe la clave (``models.py:5991``); su
    efecto es este."""
    _first, second = companies
    with sudo():
        sequences = Environment(uid=SUPERUSER_ID)['ir.sequence']
        assert sequences.with_company(second).env.company.pk == second.id


def test_an_unauthorized_company_is_refused_outside_sudo(user, companies):
    """``raise AccessError(...)`` (``:240-241``)."""
    _first, second = companies
    env = Environment(uid=user.pk,
                      context={'allowed_company_ids': [second.id]})
    with pytest.raises(AccessError):
        env.company


def test_without_the_key_the_active_company_channel_rules(companies):
    """Sin la clave, el respaldo (``:243``): aquí el canal de empresa activa
    hace el papel de ``self.user.company_id``."""
    first, _second = companies
    with sudo(), company_scope(first.id):
        assert Environment(uid=SUPERUSER_ID).company.pk == first.id
