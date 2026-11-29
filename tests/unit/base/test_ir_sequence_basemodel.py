"""``ir.sequence`` e ``ir.sequence.date_range`` son ``BaseModel``.

≙ ``odoo19c: odoo/addons/base/models/ir_sequence.py:85-376``. Diseño:
``designs/basemodel-adoption-ir-sequence.md``.

Las secuencias nativas se miden en ``pg_class`` del motor real: que el
recordset cree, altere y suelte la secuencia de PostgreSQL es lo que la
adopción no puede perder (``BaseModel.unlink`` borra con
``QuerySet.delete()``, que no llama al ``delete()`` del modelo).
"""

from datetime import date

import pytest
from django.db import connection

from addons.base.models.ir_sequence import IrSequence, IrSequenceDateRange
from addons.base.models.res_company import ResCompany
from orm.environments import Environment, sudo
from orm.models import BaseModel
from orm.utils import SUPERUSER_ID

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


@pytest.fixture(autouse=True)
def _as_superuser():
    with sudo():
        yield


def _sequences():
    return Environment(uid=SUPERUSER_ID)['ir.sequence']


def _native(name):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT 1 FROM pg_class WHERE relkind = 'S' AND relname = %s",
            [name])
        return cursor.fetchone() is not None


def test_both_models_are_basemodels():
    """``class IrSequence(models.Model)`` (``:85``) e
    ``IrSequenceDate_Range(models.Model)`` (``:295``)."""
    assert issubclass(IrSequence, BaseModel)
    assert issubclass(IrSequenceDateRange, BaseModel)


def test_create_makes_the_native_sequence():
    """``create`` (``:155-163``)."""
    seq = _sequences().create([{'name': 'BM', 'implementation': 'standard'}])
    assert _native('ir_sequence_%03d' % seq.id)


def test_unlink_drops_the_native_sequence():
    """``unlink`` (``:165-167``) por el recordset."""
    seq = _sequences().create([{'name': 'BM', 'implementation': 'standard'}])
    name = 'ir_sequence_%03d' % seq.id
    seq.unlink()
    assert not _native(name)


def test_date_range_unlink_drops_its_native_sequence():
    """``IrSequenceDate_Range.unlink`` (``:358-360``)."""
    seq = _sequences().create([{
        'name': 'BM', 'implementation': 'standard', 'use_date_range': True}])
    seq._next(sequence_date=date(2026, 1, 15))
    date_range = seq.date_range_ids
    name = 'ir_sequence_%03d_%03d' % (seq.id, date_range.id)
    assert _native(name)
    date_range.unlink()
    assert not _native(name)


def test_number_next_actual_is_a_computed_field_with_inverse():
    """``number_next_actual`` (``:98``, ``:110``): calculado con
    ``inverse``; escribirlo fija ``number_next``."""
    field = IrSequence._fields['number_next_actual']
    assert field.compute and field.inverse
    seq = _sequences().create([{'name': 'BM', 'implementation': 'no_gap'}])
    seq.write({'number_next_actual': 7})
    assert seq.number_next == 7
    assert seq.number_next_actual == 7


def test_next_by_code_takes_the_company_from_the_environment():
    """``next_by_code`` (``:278-292``): ``self.env.company``, sin
    parámetro de empresa."""
    company = ResCompany.objects.create(name='Secuencias BM', code='seq-bm')
    _sequences().create([
        {'name': 'G', 'code': 'bm.code', 'prefix': 'G', 'padding': 2},
        {'name': 'C', 'code': 'bm.code', 'prefix': 'C', 'padding': 2,
         'company_id': company.id},
    ])
    assert _sequences().with_company(company).next_by_code(
        'bm.code') == 'C01'


def test_alter_sequence_is_private_as_in_the_source():
    """``_alter_sequence`` (``:343``)."""
    assert hasattr(IrSequenceDateRange, '_alter_sequence')
    assert not hasattr(IrSequenceDateRange, 'alter_sequence')
