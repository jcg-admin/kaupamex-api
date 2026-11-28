"""``_update_dependencies`` y ``_update_exclusions`` de ``ir.module.module``.

≙ ``odoo19c: odoo/addons/base/models/ir_module.py:829-840,852-860``.
Diseño: ``designs/ir-module-update-dependencies-exclusions.md``.
"""

import pytest

from addons.base.models.ir_module import IrModuleDependency, IrModuleExclusion
from orm.environments import Environment, sudo
from orm.utils import SUPERUSER_ID

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


@pytest.fixture(autouse=True)
def _as_superuser():
    with sudo():
        yield


@pytest.fixture
def module():
    return Environment(uid=SUPERUSER_ID)['ir.module.module'].create(
        [{'name': 'links_mod', 'shortdesc': 'Links'}])


def _deps(module):
    return dict(IrModuleDependency.objects.filter(
        module_id_id=module.id).values_list('name', 'auto_install_required'))


def test_update_dependencies_inserts_and_flags_requirements(module):
    module._update_dependencies(['a', 'b'], ['a'])
    assert _deps(module) == {'a': True, 'b': False}


def test_update_dependencies_deletes_what_is_no_longer_needed(module):
    module._update_dependencies(['a', 'b'], ['a'])
    module._update_dependencies(['b'])
    assert _deps(module) == {'b': False}


def test_update_dependencies_invalidates_the_one2many(module):
    assert not module.dependencies_id
    module._update_dependencies(['a'])
    assert module.dependencies_id.mapped('name') == ['a']


def test_update_exclusions_replaces_the_set(module):
    module._update_exclusions(['x'])
    module._update_exclusions(['y'])
    assert list(IrModuleExclusion.objects.filter(
        module_id_id=module.id).values_list('name', flat=True)) == ['y']
    assert module.exclusion_ids.mapped('name') == ['y']
