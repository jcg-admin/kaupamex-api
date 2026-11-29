"""``button_install``, ``button_upgrade`` y ``button_uninstall``.

≙ ``odoo19c: odoo/addons/base/models/ir_module.py:35-40,351-474,670-681,
704-751``. Diseño: ``designs/ir-module-button-family.md``.

Los botones **programan** estados (``to install``, ``to upgrade``,
``to remove``); ejecutarlos es del cargador. El catálogo de cada caso se
construye con ``update_list`` desde manifiestos en una raíz propia, que es
como la fuente crea las filas y sus aristas.

Ajustes declarados respecto de la versión anterior de este archivo, que
fijaba la reimplementación retirada (``_request_module_change``):

- el retorno es ``ACTION_DICT`` con su ``name``, no la lista de nombres;
- el permiso es ``@assert_log_admin_access`` → ``AccessDenied``, no
  ``PermissionDenied``;
- los errores son ``UserError`` con los mensajes de la fuente;
- el ciclo de dependencias se rechaza por ``_state_update``
  (*"Recursion error"*), no por ``ModuleGraphCycle``;
- un addon no instalable no se rechaza al instalar: la fuente no lo
  comprueba en ``button_install``, y ``update_list`` ya lo deja
  ``uninstallable``, estado que ``_state_update`` no toca.
"""

import pytest
from django.test import override_settings

import modules.module
from addons.base.models import IrModuleCategory, ResCountry
from exceptions import AccessDenied, UserError
from modules.module import Manifest
from orm.environments import Environment, sudo
from orm.utils import SUPERUSER_ID

pytestmark = pytest.mark.django_db

ACTION = {
    'view_mode': 'form',
    'res_model': 'base.module.upgrade',
    'target': 'new',
    'type': 'ir.actions.act_window',
}


@pytest.fixture
def catalog(monkeypatch, tmp_path, empty_module_catalog):
    """``state_root`` ← ``state_leaf`` ← ``state_bridge`` (auto_install).

    ``base`` va instalado, como en una base de la fuente: un manifiesto sin
    ``depends`` depende de ``base`` (``Manifest``), y sin su fila la arista
    sería ``unknown``.
    """
    monkeypatch.setattr(modules.module, 'ADDONS_PATHS', (tmp_path,))
    Manifest._get_manifest_from_addons.cache_clear()
    manifests = {
        'base': {'depends': []},
        'state_root': {},
        'state_leaf': {'depends': ['state_root']},
        'state_bridge': {'depends': ['state_leaf'], 'auto_install': True},
    }

    def refresh(_scan=True, **changes):
        for name, values in changes.items():
            manifests.setdefault(name, {}).update(values)
        for name, values in manifests.items():
            folder = tmp_path / name
            folder.mkdir(exist_ok=True)
            content = {'name': name, 'version': '1.0', **values}
            (folder / '__manifest__.py').write_text(repr(content))
        Manifest._get_manifest_from_addons.cache_clear()
        if _scan:
            with sudo():
                _modules().update_list()

    refresh()
    module('base').write({'state': 'installed'})
    yield refresh
    Manifest._get_manifest_from_addons.cache_clear()


def _modules():
    return Environment(uid=SUPERUSER_ID)['ir.module.module']


def module(name):
    return _modules().search([('name', '=', name)])


def states():
    found = _modules().search([('name', '=like', 'state_%')])
    return {mod.name: mod.state for mod in found}


def install_all():
    _modules().search([('name', '=like', 'state_%')]).write(
        {'state': 'installed'})


class TestButtonInstall:
    """``:407-474``."""

    def test_it_schedules_the_dependencies_and_the_auto_install(
        self, catalog
    ):
        """``state_bridge`` entra porque su único requerido pasa a
        ``to install`` (``:420-424``)."""
        with sudo():
            assert module('state_leaf').button_install() == dict(
                ACTION, name='Install')
        assert states() == dict.fromkeys(
            ('state_root', 'state_leaf', 'state_bridge'), 'to install')

    def test_skip_auto_install_leaves_the_bridge(self, catalog):
        """``config.get('skip_auto_install')`` (``:435-436``)."""
        with sudo(), override_settings(SKIP_AUTO_INSTALL=True):
            module('state_leaf').button_install()
        assert states()['state_bridge'] == 'uninstalled'
        assert states()['state_leaf'] == 'to install'

    def test_a_country_bridge_needs_a_company_in_its_country(
        self, catalog
    ):
        """``not module.country_ids or module.country_ids &
        company_countries`` (``:423-425``). Qué lo haría fallar: ignorar
        el país y auto instalar siempre."""
        ResCountry.objects.create(name='Probe Nowhere', code='ZQ')
        catalog(state_bridge={'countries': ['zq']})
        with sudo():
            module('state_leaf').button_install()
        assert states()['state_bridge'] == 'uninstalled'

    def test_an_unknown_dependency_is_refused_before_any_write(
        self, catalog
    ):
        """``dep.state == 'unknown'`` (``:388-392``)."""
        catalog(state_leaf={'depends': ['state_root', 'missing_module']})
        with sudo(), pytest.raises(
                UserError, match='not available in your system'):
            module('state_leaf').button_install()
        assert set(states().values()) == {'uninstalled'}

    def test_a_dependency_cycle_is_a_recursion_error(self, catalog):
        """``level < 1`` (``:379-380``)."""
        catalog(state_root={'depends': ['state_leaf']})
        with sudo(), pytest.raises(UserError, match='Recursion error'):
            module('state_leaf').button_install()

    def test_an_individual_exclusion_is_refused(self, catalog):
        """``:441-451``."""
        catalog(state_root={'excludes': ['state_bridge']})
        with sudo(), pytest.raises(UserError, match='are incompatible'):
            module('state_leaf').button_install()

    def test_an_exclusive_category_admits_one_dependency_chain(
        self, catalog
    ):
        """``:453-472``: dos módulos de la categoría exclusiva fuera de la
        clausura uno del otro. Qué lo haría fallar: no mirar las categorías
        exclusivas."""
        catalog(state_alone={'category': 'Probe Exclusive'},
                state_other={'category': 'Probe Exclusive'})
        IrModuleCategory.objects.filter(name='Probe Exclusive').update(
            exclusive=True)
        module('state_other').write({'state': 'installed'})
        with sudo(), pytest.raises(UserError, match='incompatible modules'):
            module('state_alone').button_install()

    def test_a_missing_external_dependency_names_the_state(self, catalog):
        """``check_external_dependencies`` (``:351-376``)."""
        catalog(state_leaf={
            'depends': ['state_root'],
            'external_dependencies': {'python': ['kaupamex_missing_pkg']},
        })
        with sudo(), pytest.raises(
                UserError, match='Unable to install module "state_leaf"'):
            module('state_leaf').button_install()

    def test_it_requires_an_administrator(self, catalog, user):
        """``@assert_log_admin_access`` (``:57-74``): un usuario sin el
        grupo de ajustes no programa nada."""
        with pytest.raises(AccessDenied):
            module('state_leaf').with_user(user.pk).button_install()
        assert set(states().values()) == {'uninstalled'}


class TestButtonUpgrade:
    """``:704-751``."""

    def test_it_schedules_the_installed_dependents(self, catalog):
        install_all()
        with sudo():
            assert module('state_root').button_upgrade() == dict(
                ACTION, name='Apply Schedule Upgrade')
        assert set(states().values()) == {'to upgrade'}

    def test_an_uninstalled_module_is_refused(self, catalog):
        with sudo(), pytest.raises(UserError, match='It is not installed'):
            module('state_leaf').button_upgrade()

    def test_a_new_dependency_is_installed(self, catalog):
        """``update_list`` crea la arista y ``:739-750`` instala lo
        nuevo. Qué lo haría fallar: no llamar a ``update_list`` o no
        instalar las dependencias ``uninstalled``."""
        install_all()
        catalog(state_new={})
        catalog(_scan=False,
                state_leaf={'depends': ['state_root', 'state_new']})
        with sudo():
            module('state_leaf').button_upgrade()
        assert states()['state_new'] == 'to install'
        assert states()['state_leaf'] == 'to upgrade'

    def test_an_empty_recordset_does_nothing(self, catalog):
        with sudo():
            assert _modules().browse().button_upgrade() is None


class TestButtonUninstall:
    """``:670-681``."""

    def test_it_schedules_the_dependents_without_deleting(self, catalog):
        install_all()
        with sudo():
            assert module('state_root').button_uninstall() == dict(
                ACTION, name='Uninstall')
        assert set(states().values()) == {'to remove'}
        assert len(module('state_bridge').dependencies_id) == 1

    def test_a_server_wide_module_is_refused(self, catalog):
        install_all()
        with sudo(), override_settings(SERVER_WIDE_MODULES=['state_root']):
            with pytest.raises(UserError, match='cannot be uninstalled'):
                module('state_root').button_uninstall()

    def test_an_uninstalled_module_is_refused(self, catalog):
        with sudo(), pytest.raises(UserError, match='already been'):
            module('state_leaf').button_uninstall()
