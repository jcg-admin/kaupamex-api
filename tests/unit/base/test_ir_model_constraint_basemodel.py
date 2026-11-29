"""``ir.model.constraint`` es un ``BaseModel`` y opera sobre el recordset.

≙ ``odoo19c: odoo/addons/base/models/ir_model.py:1850-2003``. Diseño:
``designs/basemodel-adoption-ir-model-constraint.md``.
"""

import pytest

from addons.base.models.ir_model import (
    IrModel,
    IrModelConstraint,
    IrModelData,
)
from addons.base.models.ir_module import IrModule
from addons.base.models.res_device import ResDeviceLog
from exceptions import AccessError
from orm import registry
from orm.environments import Environment, sudo
from orm.models import BaseModel
from orm.utils import SUPERUSER_ID

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


def _constraints():
    return Environment(uid=SUPERUSER_ID)['ir.model.constraint']


def _module(name):
    row, _ = IrModule.objects.get_or_create(
        name=name, defaults={'shortdesc': name, 'state': 'installed'})
    return row


def _reflected(model_cls):
    IrModel.objects.get_or_create(
        model=registry.identity_of(model_cls),
        defaults={'name': model_cls._meta.verbose_name})


def test_ir_model_constraint_is_a_basemodel():
    """``class IrModelConstraint(models.Model)`` (``:1850``)."""
    assert issubclass(IrModelConstraint, BaseModel)


def test_reflect_constraint_returns_a_record_when_it_creates():
    """``return self.browse(cons_id)`` tras el ``INSERT`` (``:1951-1963``)."""
    _module('cons_bm_a')
    _reflected(ResDeviceLog)
    with sudo():
        record = _constraints()._reflect_constraint(
            ResDeviceLog, 'cons_bm_a_uniq', 'u', 'UNIQUE (name)', 'cons_bm_a')
        assert isinstance(record, BaseModel)
        assert len(record) == 1
        assert record.definition == 'UNIQUE (name)'


def test_reflect_constraint_returns_none_when_nothing_changed():
    """``return None`` (``:1976``)."""
    _module('cons_bm_b')
    _reflected(ResDeviceLog)
    with sudo():
        _constraints()._reflect_constraint(
            ResDeviceLog, 'cons_bm_b_uniq', 'u', 'UNIQUE (name)', 'cons_bm_b')
        assert _constraints()._reflect_constraint(
            ResDeviceLog, 'cons_bm_b_uniq', 'u', 'UNIQUE (name)',
            'cons_bm_b') is None


def test_reflect_constraints_registers_the_external_id():
    """``_reflect_constraints`` (``:1978-1981``) recibe nombres, y
    ``_reflect_model`` (``:1983-2003``) registra
    ``<módulo>.constraint_<nombre>`` cuando crea o modifica el registro.
    Una fila sin cambios sólo pasa por ``_load_xmlid``, que no crea nada;
    por eso se parte de la fila ausente."""
    _module('base')
    _reflected(IrModelConstraint)
    IrModelConstraint.objects.filter(
        name='ir_model_constraint_module_name_uniq').delete()
    with sudo():
        _constraints()._reflect_constraints(['ir.model.constraint'])
    data = IrModelData.objects.get(
        module='base', name='constraint_ir_model_constraint_module_name_uniq')
    record = IrModelConstraint.objects.get(
        name='ir_model_constraint_module_name_uniq', module__name='base')
    assert data.model == 'ir.model.constraint'
    assert data.res_id == record.pk
    # ``cons.message`` es el mensaje que el modelo declara; el que Django pone
    # por defecto no lo es (``:1992-1994``).
    assert record.message == ''


def test_unlink_removes_the_recordset_and_keeps_shared_names_alive():
    """``unlink`` (``:1873-1924``): la guarda de propiedad sólo salta el
    DDL; ``super().unlink()`` borra el recordset entero."""
    _module('cons_bm_c')
    other = _module('cons_bm_d')
    _reflected(ResDeviceLog)
    with sudo():
        mine = _constraints()._reflect_constraint(
            ResDeviceLog, 'cons_bm_shared', 'u', 'UNIQUE (name)', 'cons_bm_c')
        _constraints()._reflect_constraint(
            ResDeviceLog, 'cons_bm_shared', 'u', 'UNIQUE (name)', 'cons_bm_d')
        mine.unlink()
        left = _constraints().search([('name', '=', 'cons_bm_shared')])
        assert left.module.id == other.id


def test_unlink_checks_access(user):
    """``self.check_access('unlink')`` (``:1874``)."""
    _module('cons_bm_e')
    _reflected(ResDeviceLog)
    with sudo():
        record = _constraints()._reflect_constraint(
            ResDeviceLog, 'cons_bm_e_uniq', 'u', 'UNIQUE (name)', 'cons_bm_e')
    with pytest.raises(AccessError):
        record.with_user(user).unlink()


def test_unlink_reports_only_the_schema_objects_it_owns(caplog):
    """La guarda de propiedad (``:1882-1890``) decide qué objeto de esquema
    se suelta; aquí, sin el DDL, qué nombre queda anotado como huérfano."""
    _module('cons_bm_f')
    _module('cons_bm_g')
    _reflected(ResDeviceLog)
    with sudo():
        own = _constraints()._reflect_constraint(
            ResDeviceLog, 'cons_bm_own', 'u', 'UNIQUE (name)', 'cons_bm_f')
        shared = _constraints()._reflect_constraint(
            ResDeviceLog, 'cons_bm_shared2', 'u', 'UNIQUE (name)',
            'cons_bm_f')
        _constraints()._reflect_constraint(
            ResDeviceLog, 'cons_bm_shared2', 'u', 'UNIQUE (name)',
            'cons_bm_g')
        with caplog.at_level('INFO'):
            (own | shared).unlink()
    logged = caplog.text
    assert 'cons_bm_own@' in logged
    assert 'cons_bm_shared2@' not in logged
