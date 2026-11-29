"""``uninstalled_l10n_module_ids`` de ``res.company``.

≙ ``odoo19c: odoo/addons/base/models/res_company.py:95,205-241``.
Diseño: ``designs/res-company-uninstalled-l10n-module-ids.md``.
"""

import pytest

from addons.base.models import ResCompany, ResCountry
from orm.environments import Environment, sudo
from orm.utils import SUPERUSER_ID

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


@pytest.fixture(autouse=True)
def _as_superuser():
    with sudo():
        yield


@pytest.fixture
def land():
    return ResCountry.objects.create(name='Probe Land', code='ZQ')


@pytest.fixture
def other_land():
    return ResCountry.objects.create(name='Other Land', code='ZR')


def _module(name, country, state='uninstalled', auto_install=True):
    module = Environment(uid=SUPERUSER_ID)['ir.module.module'].create(
        [{'name': name, 'shortdesc': name, 'state': state,
          'auto_install': auto_install}])
    module.country_ids = [country]
    return module


def _company(country):
    company = ResCompany.objects.create(
        code=f'l10n-{country.code}', name=f'L10n {country.code}')
    company.country_id = country
    return company


def _ids(company):
    return {module.id for module in company.uninstalled_l10n_module_ids}


def test_a_waiting_localisation_module_appears(land):
    module = _module('l10n_zq_probe', land)
    assert _ids(_company(land)) == {module.id}


def test_installed_or_foreign_or_blocked_modules_stay_out(land, other_land):
    _module('l10n_zq_done', land, state='installed')
    _module('l10n_zr_probe', other_land)
    _module('l10n_zq_manual', land, auto_install=False)
    blocked = _module('l10n_zq_blocked', land)
    _module('l10n_zq_base', land, state='uninstalled', auto_install=False)
    blocked._update_dependencies(['l10n_zq_base'], ['l10n_zq_base'])
    assert _ids(_company(land)) == set()


def test_a_company_without_country_has_none(land):
    _module('l10n_zq_probe', land)
    company = ResCompany.objects.create(code='l10n-none', name='No land')
    assert _ids(company) == set()
