"""``update_list``, ``_update_from_terp`` y ``_update_countries``.

≙ ``odoo19c: odoo/addons/base/models/ir_module.py:785-827,842-850``.
Diseño: ``designs/ir-module-update-list.md``.
"""

import pytest

import modules.module
from addons.base.models import ResCompany, ResCountry
from modules.module import Manifest, adapt_version
from orm.environments import Environment, sudo
from orm.utils import SUPERUSER_ID

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


@pytest.fixture(autouse=True)
def _as_superuser():
    with sudo():
        yield


@pytest.fixture
def addons_root(monkeypatch, tmp_path):
    """Una raíz de addons que sólo contiene los de la prueba."""
    monkeypatch.setattr(modules.module, 'ADDONS_PATHS', (tmp_path,))
    Manifest._get_manifest_from_addons.cache_clear()
    yield tmp_path
    Manifest._get_manifest_from_addons.cache_clear()


def _addon(root, name, **manifest):
    folder = root / name
    folder.mkdir()
    content = {'name': name.title(), 'version': '1.0', **manifest}
    (folder / '__manifest__.py').write_text(repr(content))
    return folder


def _modules():
    return Environment(uid=SUPERUSER_ID)['ir.module.module']


def test_update_countries_links_upper_codes_and_drops_the_rest():
    land = ResCountry.objects.create(name='Probe Land', code='ZQ')
    gone = ResCountry.objects.create(name='Gone Land', code='ZR')
    module = _modules().create([{'name': 'probe_countries',
                                 'shortdesc': 'C'}])
    module.country_ids = [gone]
    module._update_countries(['zq'])
    assert {c.id for c in module.country_ids} == {land.id}


def test_update_list_creates_then_leaves_a_new_module(addons_root):
    _addon(addons_root, 'probe_new_addon', countries=['zq'],
           depends=['base'])
    land = ResCountry.objects.create(name='Probe Land', code='ZQ')
    assert _modules().update_list() == [0, 1]
    module = _modules().search([('name', '=', 'probe_new_addon')])
    assert module.state == 'uninstalled'
    assert {c.id for c in module.country_ids} == {land.id}
    assert {d.name for d in module.dependencies_id} == {'base'}
    assert _modules().update_list() == [0, 0]


def test_update_list_reinstates_an_installable_module(addons_root):
    _addon(addons_root, 'probe_back_addon')
    _modules().create([{'name': 'probe_back_addon', 'shortdesc': 'B',
                        'state': 'uninstallable'}])
    _modules().update_list()
    module = _modules().search([('name', '=', 'probe_back_addon')])
    assert module.state == 'uninstalled'


def test_a_new_version_counts_as_updated(addons_root):
    _addon(addons_root, 'probe_ver_addon', version='2.0')
    _modules().create([{'name': 'probe_ver_addon', 'shortdesc': 'V',
                        'state': 'installed',
                        'latest_version': adapt_version('1.0')}])
    assert _modules().update_list()[0] == 1


def test_update_countries_invalidates_the_company_list(addons_root):
    land = ResCountry.objects.create(name='Probe Land', code='ZQ')
    company = ResCompany.objects.create(code='upd-zq', name='Upd ZQ')
    company.country_id = land
    module = _modules().create([{'name': 'l10n_zq_upd', 'shortdesc': 'L',
                                 'auto_install': True}])
    assert module.id not in {m.id for m in
                             company.uninstalled_l10n_module_ids}
    module._update_countries(['ZQ'])
    assert module.id in {m.id for m in company.uninstalled_l10n_module_ids}
