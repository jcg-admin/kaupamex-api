"""``ir.model.data`` sobre ``models.BaseModel``: ``create``, ``write``,
``unlink`` y ``copy_data``.

≙ ``odoo19c: odoo/addons/base/models/ir_model.py:2218,2313-2339``.
Diseño: ``designs/ir-model-data-basemodel.md``.
"""

import pytest

import models
from addons.base.models import IrModelData
from orm.environments import Environment, sudo
from orm.registry import Registry

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


@pytest.fixture(autouse=True)
def _as_superuser():
    with sudo():
        yield


@pytest.fixture
def cleared(monkeypatch):
    """Las familias que vacía cada llamada a ``Registry.clear_cache``."""
    calls = []
    original = Registry.clear_cache

    def recorder(self, *cache_names):
        calls.append(cache_names or ('default',))
        return original(self, *cache_names)

    monkeypatch.setattr(Registry, 'clear_cache', recorder)
    return calls


def _flat(calls):
    return {name for names in calls for name in names}


def _data():
    return Environment()['ir.model.data']


def _vals(name, model='res.partner'):
    return {'name': name, 'module': 'crud_test', 'model': model,
            'res_id': 1, 'noupdate': True}


def test_model_data_is_a_basemodel():
    assert issubclass(IrModelData, models.BaseModel)


def test_create_takes_a_list_and_returns_the_recordset():
    rows = _data().create([_vals('a_one'), _vals('a_two')])
    assert rows.mapped('name') == ['a_one', 'a_two']
    assert IrModelData.objects.filter(module='crud_test').count() == 2


def test_create_of_a_group_identity_clears_groups(cleared):
    _data().create([_vals('g_one', model='res.groups')])
    assert 'groups' in _flat(cleared)


def test_create_of_another_model_does_not_clear_groups(cleared):
    _data().create([_vals('p_one')])
    assert 'groups' not in _flat(cleared)


def test_write_clears_default(cleared):
    row = _data().create([_vals('w_one')])
    cleared.clear()
    row.write({'noupdate': False})
    assert 'default' in _flat(cleared)


def test_write_to_a_group_identity_clears_groups(cleared):
    row = _data().create([_vals('w_two')])
    cleared.clear()
    row.write({'model': 'res.groups'})
    assert 'groups' in _flat(cleared)


def test_unlink_clears_default_and_groups(cleared):
    row = _data().create([_vals('u_one', model='res.groups')])
    cleared.clear()
    row.unlink()
    assert {'default', 'groups'} <= _flat(cleared)
    assert not IrModelData.objects.filter(name='u_one').exists()


def test_copy_data_appends_a_hex_suffix_per_record():
    rows = _data().create([_vals('c_one'), _vals('c_two')])
    vals_list = rows.copy_data()
    assert [v['name'][:-5] for v in vals_list] == ['c_one', 'c_two']
    for vals in vals_list:
        suffix = vals['name'][-5:]
        assert suffix[0] == '_' and int(suffix[1:], 16) >= 0


def test_django_save_of_a_group_identity_clears_groups(cleared):
    IrModelData.objects.create(**_vals('s_one', model='res.groups'))
    assert 'groups' in _flat(cleared)


def test_queryset_delete_of_a_group_identity_clears_groups(cleared):
    IrModelData.objects.create(**_vals('d_one', model='res.groups'))
    cleared.clear()
    IrModelData.objects.filter(name='d_one').delete()
    assert 'groups' in _flat(cleared)
