"""``ir.model.relation`` es un ``BaseModel`` y opera sobre el recordset.

≙ ``odoo19c: odoo/addons/base/models/ir_model.py:2006-2069``. Diseño:
``designs/basemodel-adoption-ir-model-relation.md``.
"""

import pytest

from addons.base.models.ir_model import IrModel, IrModelRelation
from addons.base.models.ir_module import IrModule
from addons.base.models.res_device import ResDeviceLog
from exceptions import AccessError
from orm import registry
from orm.environments import Environment, sudo
from orm.models import BaseModel
from orm.utils import SUPERUSER_ID

pytestmark = [pytest.mark.unit, pytest.mark.django_db]

#: Una tabla intermedia que existe en la base: ``_module_data_uninstall``
#: sólo cuenta como soltable la tabla que ``table_exists`` encuentra
#: (``:2041-2042``). El puerto no emite el ``DROP``, así que nombrarla no la
#: toca.
TABLE = 'ir_ui_view_group_rel'


def _relations():
    return Environment(uid=SUPERUSER_ID)['ir.model.relation']


def _module(name):
    row, _ = IrModule.objects.get_or_create(
        name=name, defaults={'shortdesc': name, 'state': 'installed'})
    return row


def _reflected_model():
    IrModel.objects.get_or_create(
        model=registry.identity_of(ResDeviceLog),
        defaults={'name': 'Registro de dispositivo'})


def test_ir_model_relation_is_a_basemodel():
    """``class IrModelRelation(models.Model)`` (``:2006``)."""
    assert issubclass(IrModelRelation, BaseModel)


def test_reflect_relation_is_called_on_the_model():
    """``_reflect_relation(self, model, table, module)`` (``:2051``): la
    fila queda y se lee por el recordset."""
    _module('rel_bm_a')
    _reflected_model()
    with sudo():
        _relations()._reflect_relation(ResDeviceLog, TABLE, 'rel_bm_a')
        found = _relations().search([('name', '=', TABLE)])
    assert len(found) == 1
    assert found.module.name == 'rel_bm_a'


def test_module_data_uninstall_operates_on_self():
    """``_module_data_uninstall(self)`` (``:2022-2049``): la fuente lo
    invoca sobre el resultado de ``search`` (``:2599-2600``)."""
    module = _module('rel_bm_b')
    _reflected_model()
    with sudo():
        _relations()._reflect_relation(ResDeviceLog, TABLE, 'rel_bm_b')
        relations = _relations().search([('module', 'in', [module.id])])
        dropped = relations._module_data_uninstall()
        assert not relations.exists()
    assert dropped == [TABLE]


def test_a_table_with_an_owner_outside_self_survives():
    """La guarda de propiedad (``:2034-2039``) compara contra ``self.ids``:
    la tabla no se suelta, pero ``self.unlink()`` (``:2044``) borra el
    recordset entero y queda sólo la fila del otro módulo."""
    mine = _module('rel_bm_c')
    _module('rel_bm_d')
    _reflected_model()
    with sudo():
        _relations()._reflect_relation(ResDeviceLog, TABLE, 'rel_bm_c')
        _relations()._reflect_relation(ResDeviceLog, TABLE, 'rel_bm_d')
        relations = _relations().search([('module', 'in', [mine.id])])
        assert relations._module_data_uninstall() == []
        left = _relations().search([('name', '=', TABLE)])
        assert left.module.name == 'rel_bm_d'


def test_module_data_uninstall_needs_the_system_group(user):
    """``if not self.env.is_system(): raise AccessError`` (``:2026-2027``)."""
    with pytest.raises(AccessError):
        _relations().with_user(user).browse()._module_data_uninstall()
