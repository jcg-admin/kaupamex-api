"""``parent_id`` y ``child_ids`` de ``ir.module.category``, y
``_update_category``.

≙ ``odoo19c: odoo/addons/base/models/ir_module.py:83-84,862-877``.
Diseño: ``designs/ir-module-category-parent-id.md``.
"""

import logging

import pytest

from addons.base.models.ir_module import IrModuleCategory
from orm.environments import Environment, sudo
from orm.utils import SUPERUSER_ID
from tools.sql import SQL

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


@pytest.fixture(autouse=True)
def _as_superuser():
    with sudo():
        yield


def _env():
    return Environment(uid=SUPERUSER_ID)


def test_parent_id_keeps_the_column_and_child_ids_reads_children():
    field = IrModuleCategory._meta.get_field('parent_id')
    assert (field.name, field.column) == ('parent_id', 'parent_id')
    categories = _env()['ir.module.category']
    root = categories.create([{'name': 'PRoot'}])
    child = categories.create([{'name': 'PChild', 'parent_id': root.id}])
    assert child.parent_id == root
    assert root.child_ids == child


def test_update_category_creates_the_path_and_writes_the_leaf():
    module = _env()['ir.module.module'].create(
        [{'name': 'categ_mod', 'shortdesc': 'C'}])
    module._update_category('CatTop/CatLeaf')
    assert module.category_id.name == 'CatLeaf'
    assert module.category_id.parent_id.name == 'CatTop'


def test_update_category_with_the_same_path_does_not_write(monkeypatch):
    module = _env()['ir.module.module'].create(
        [{'name': 'categ_same', 'shortdesc': 'S'}])
    module._update_category('SameTop/SameLeaf')
    writes = []
    monkeypatch.setattr(
        type(module), 'write',
        lambda self, vals: writes.append(vals))
    module._update_category('SameTop/SameLeaf')
    assert writes == []


def test_update_category_cuts_a_persisted_loop(caplog):
    module = _env()['ir.module.module'].create(
        [{'name': 'categ_loop', 'shortdesc': 'L'}])
    module._update_category('LoopA/LoopB')
    leaf = module.category_id
    top = leaf.parent_id
    _env().execute_query(SQL(
        'UPDATE ir_module_category SET parent_id = %s WHERE id = %s',
        leaf.id, top.id))
    top.invalidate_recordset(['parent_id'])
    with caplog.at_level(logging.WARNING):
        module._update_category('LoopA/LoopB')
    assert 'ancestry loop has been detected and fixed' in caplog.text
