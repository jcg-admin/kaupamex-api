"""``ir.profile`` es un ``BaseModel`` y sus métodos operan sobre el recordset.

≙ ``odoo19c: odoo/addons/base/models/ir_profile.py:21-229``. Diseño:
``designs/basemodel-adoption-ir-profile.md``.
"""

import datetime
import json

import pytest
from django.utils import timezone

from addons.base.models.ir_profile import IrProfile
from exceptions import UserError
from orm.environments import Environment, sudo
from orm.models import BaseModel
from orm.utils import SUPERUSER_ID

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


@pytest.fixture(autouse=True)
def _as_superuser():
    with sudo():
        yield


def _profiles():
    return Environment(uid=SUPERUSER_ID)['ir.profile']


def _trace(start, memory=None):
    entry = {'start': start, 'exec_context': [], 'stack': []}
    if memory is not None:
        entry['memory'] = memory
    return entry


def _create(**values):
    defaults = {'name': 'probe', 'session': 'probe-session',
                'init_stack_trace': json.dumps([])}
    return _profiles().create([{**defaults, **values}])


def test_ir_profile_is_a_basemodel():
    """``class IrProfile(models.Model)`` (``:21``)."""
    assert issubclass(IrProfile, BaseModel)
    assert _profiles().browse() == _profiles().browse()


def test_gc_profile_unlinks_the_old_profiles_through_the_recordset():
    """``_gc_profile`` (``:52-58``): ``search`` + ``unlink``, y devuelve
    ``(hechos, restantes)``."""
    old = _create(name='old')
    fresh = _create(name='fresh')
    IrProfile.objects.filter(pk=old.id).update(
        create_date=timezone.now() - datetime.timedelta(days=31))
    assert _profiles()._gc_profile() == (1, False)
    assert not _profiles().search([('id', '=', old.id)])
    assert _profiles().search([('id', '=', fresh.id)])


def test_memory_traces_need_every_profile_measured():
    """``_has_memory_traces`` (``:60-68``) itera el recordset: uno sin
    memoria basta para ``False``."""
    measured = _create(traces_async=json.dumps([_trace(1.0, 100)]))
    unmeasured = _create(traces_async=json.dumps([_trace(1.0)]))
    assert measured._has_memory_traces() is True
    assert (measured | unmeasured)._has_memory_traces() is False


def test_memory_data_is_baselined_across_the_recordset():
    """``_get_memory_data`` (``:70-88``): la línea base es la primera
    medición del conjunto."""
    first = _create(traces_async=json.dumps([_trace(1.0, 100)]))
    second = _create(traces_async=json.dumps([_trace(2.0, 130)]))
    points = (first | second)._get_memory_data()['points']
    assert [p['memory'] for p in points] == [0, 30]
    assert [p['abs_memory'] for p in points] == [100, 130]


def test_default_params_read_the_whole_recordset():
    """``_default_profile_params`` (``:102-112``)."""
    with_sql = _create(sql=json.dumps([]))
    with_traces = _create(traces_async=json.dumps([_trace(1.0)]))
    params = (with_sql | with_traces)._default_profile_params()
    assert params['combined_profile'] is True
    assert params['frames_profile'] is False


def test_speedscope_needs_one_initial_stack_trace():
    """``_generate_speedscope`` (``:127-135``)."""
    one = _create(init_stack_trace=json.dumps([]))
    other = _create(init_stack_trace=json.dumps([['file.py', 1, 'f', '']]))
    params = one._parse_params({})
    with pytest.raises(UserError, match='same initial stack trace'):
        (one | other)._generate_speedscope(params)


def test_the_urls_are_computed_per_record():
    """``_compute_config_url`` y ``_compute_speedscope_url``
    (``:90-92,161-164``)."""
    first, second = _create(), _create()
    both = first | second
    assert both.mapped('config_url') == [
        f'/web/profile_config/{first.id}', f'/web/profile_config/{second.id}']
    assert first.speedscope_url == f'/web/speedscope/{first.id}'


def test_view_speedscope_joins_the_ids():
    """``action_view_speedscope`` (``:223-229``)."""
    first, second = _create(), _create()
    action = (first | second).action_view_speedscope()
    assert action['url'] == f'/web/profile_config/{first.id},{second.id}'
