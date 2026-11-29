"""
El catálogo no instala código ni reemplaza el estado persistido de una base.
"""

import io

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError

from addons.base.models import IrModule, IrModuleCategory, IrModuleDependency
import modules.module
from addons.base.management.commands import update_module_list as catalog
from modules.module import Manifest, adapt_version
from orm.environments import sudo

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _elevated():
    """Las pruebas de la fuente corren como superusuario; bajo ``BaseModel``
    la ACL de ``ir.module.category`` rehúsa una lectura sin usuario."""
    with sudo():
        yield


_CATALOG = {}


@pytest.fixture
def manifests(monkeypatch, tmp_path):
    """Los manifiestos de la prueba, en una raíz de addons propia.

    Se escriben en disco al llamar a :func:`refresh`, no aquí: las pruebas
    los modifican después de pedir el fixture. ``update_list`` los lee con
    ``Manifest.all_addon_manifests`` (``odoo19c: ir_module.py:795``).
    """
    values = {
        'catalog_root': {
            'name': 'Catalog Root',
            'license': 'LGPL-3',
            'depends': [],
            'installable': True,
        },
        'catalog_leaf': {
            'name': 'Catalog Leaf',
            'license': 'LGPL-3',
            'depends': ['catalog_root'],
            'installable': True,
        },
    }
    monkeypatch.setattr(modules.module, 'ADDONS_PATHS', (tmp_path,))
    monkeypatch.setitem(_CATALOG, 'root', tmp_path)
    monkeypatch.setitem(_CATALOG, 'values', values)
    monkeypatch.setattr(
        catalog.Command,
        '_report_auto_install_gaps',
        lambda self, installed: None,
    )
    yield values
    Manifest._get_manifest_from_addons.cache_clear()


def refresh(**options):
    if 'root' in _CATALOG:
        for name, content in _CATALOG['values'].items():
            folder = _CATALOG['root'] / name
            folder.mkdir(exist_ok=True)
            (folder / '__manifest__.py').write_text(repr(content))
        Manifest._get_manifest_from_addons.cache_clear()
    call_command('update_module_list', stdout=io.StringIO(), **options)


def test_refresh_does_not_install_importable_code(manifests, monkeypatch):
    monkeypatch.setattr(
        modules.module, 'installed_addon_names', lambda: set(manifests)
    )
    refresh()
    assert set(
        IrModule.objects.filter(name__in=manifests).values_list(
            'state', flat=True
        )
    ) == {IrModule.STATE_UNINSTALLED}


def test_refresh_preserves_existing_state_and_updates_metadata(manifests):
    IrModule.objects.bulk_create(
        [
            IrModule(name='catalog_root', state=IrModule.STATE_INSTALLED),
            IrModule(name='catalog_leaf', state=IrModule.STATE_UNINSTALLED),
        ]
    )
    refresh()
    assert (
        IrModule.objects.get(name='catalog_root').state
        == IrModule.STATE_INSTALLED
    )
    assert (
        IrModule.objects.get(name='catalog_leaf').state
        == IrModule.STATE_UNINSTALLED
    )
    assert (
        IrModule.objects.get(name='catalog_leaf').shortdesc == 'Catalog Leaf'
    )
    assert list(
        IrModuleDependency.objects.filter(
            module_id__name='catalog_leaf'
        ).values_list('name', flat=True)
    ) == ['catalog_root']


def test_refresh_preserves_installed_version_when_manifest_changes(manifests):
    IrModule.objects.bulk_create(
        [
            IrModule(
                name='catalog_root',
                state=IrModule.STATE_INSTALLED,
                version='1.0',
                latest_version='0.9',
            )
        ]
    )
    manifests['catalog_root']['version'] = '2.0'
    refresh()
    row = IrModule.objects.get(name='catalog_root')
    assert row.version == adapt_version('2.0')
    assert row.latest_version == '0.9'
    assert row.state == IrModule.STATE_INSTALLED


def test_new_catalog_entry_has_unknown_installed_version(manifests):
    manifests['catalog_root']['version'] = '2.0'
    refresh()
    row = IrModule.objects.get(name='catalog_root')
    assert row.version == adapt_version('2.0')
    assert row.latest_version is None
    assert row.state == IrModule.STATE_UNINSTALLED


def test_dry_run_preserves_both_version_sources(manifests):
    IrModule.objects.bulk_create(
        [
            IrModule(
                name='catalog_root',
                state=IrModule.STATE_INSTALLED,
                version='1.0',
                latest_version='0.9',
            )
        ]
    )
    manifests['catalog_root']['version'] = '2.0'
    refresh(dry_run=True)
    row = IrModule.objects.get(name='catalog_root')
    assert (row.version, row.latest_version) == ('1.0', '0.9')


def test_manifest_change_cannot_silently_uninstall_an_installed_module(
    manifests,
):
    IrModule.objects.bulk_create(
        [
            IrModule(name='catalog_leaf', state=IrModule.STATE_INSTALLED),
        ]
    )
    manifests['catalog_leaf']['installable'] = False
    refresh()
    assert (
        IrModule.objects.get(name='catalog_leaf').state
        == IrModule.STATE_INSTALLED
    )


def test_catalog_refresh_is_atomic_on_dependency_failure(
    manifests, monkeypatch
):
    # La escritura de dependencias vive en ``IrModule._update_dependencies``
    # (``odoo19c: ir_module.py:829-840``), que ``update_list`` invoca.
    original = IrModule._update_dependencies

    def fail(self, depends=None, auto_install_requirements=()):
        if self.name == 'catalog_leaf':
            raise RuntimeError('dependency write failed')
        return original(self, depends, auto_install_requirements)

    monkeypatch.setattr(IrModule, '_update_dependencies', fail)
    with pytest.raises(RuntimeError, match='dependency write failed'):
        refresh()
    assert not IrModule.objects.filter(name__in=manifests).exists()


def test_unknown_database_is_rejected_before_catalog_writes(manifests):
    with pytest.raises(CommandError, match='database'):
        refresh(database='not_registered')
    assert not IrModule.objects.filter(name__in=manifests).exists()


def test_dry_run_does_not_change_states_or_dependencies(manifests):
    IrModule.objects.bulk_create(
        [
            IrModule(name='catalog_root', state=IrModule.STATE_INSTALLED),
        ]
    )
    refresh(dry_run=True)
    assert IrModule.objects.filter(name__in=manifests).count() == 1
    assert (
        IrModule.objects.get(name='catalog_root').state
        == IrModule.STATE_INSTALLED
    )
    assert not IrModuleDependency.objects.filter(
        module_id__name__in=manifests
    ).exists()


def test_refresh_populates_category_relation_and_preserves_manifest_path(
    manifests,
):
    manifests['catalog_root']['category'] = 'Contract Catalog/Child'
    manifests['catalog_leaf']['category'] = 'Contract Catalog/Other'
    refresh()

    root = IrModule.objects.get(name='catalog_root')
    leaf = IrModule.objects.get(name='catalog_leaf')
    assert root.category_path == 'Contract Catalog/Child'
    assert root.category_id.name == 'Child'
    assert root.category_id.parent_id.name == 'Contract Catalog'
    assert leaf.category_id.parent_id_id == root.category_id.parent_id_id
    assert leaf.category_id != root.category_id


def test_category_dry_run_never_creates_a_tree(manifests):
    manifests['catalog_root']['category'] = 'Contract Dry Run/Child'
    before = IrModuleCategory.objects.count()
    refresh(dry_run=True)
    assert IrModuleCategory.objects.count() == before
    assert not IrModuleCategory.objects.filter(
        name='Contract Dry Run'
    ).exists()


def test_category_identity_collision_rolls_back_catalogue_updates(manifests):
    manifests['catalog_root']['category'] = 'Contract A B'
    manifests['catalog_leaf']['category'] = 'Contract A_B'

    with pytest.raises(ValidationError, match='colisi'):
        refresh()

    assert not IrModule.objects.filter(name__in=manifests).exists()
    assert not IrModuleCategory.objects.filter(
        name__startswith='Contract A'
    ).exists()


@pytest.mark.parametrize(
    'previous,installable,expected',
    [
        ('uninstallable', True, 'uninstalled'),
        # La fuente sólo devuelve a ``uninstalled`` el que vuelve a ser
        # instalable; uno ``uninstalled`` que deja de serlo no cambia
        # (``odoo19c: ir_module.py:805-806``).
        ('uninstalled', False, 'uninstalled'),
    ],
)
def test_availability_refresh_only_changes_non_operational_states(
    manifests, previous, installable, expected
):
    IrModule.objects.bulk_create(
        [IrModule(name='catalog_leaf', state=previous)]
    )
    manifests['catalog_leaf']['installable'] = installable
    refresh()
    assert IrModule.objects.get(name='catalog_leaf').state == expected
