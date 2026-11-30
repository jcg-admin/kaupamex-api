"""``ir.config_parameter`` sobre ``models.BaseModel``.

≙ ``odoo19c: odoo/addons/base/models/ir_config_parameter.py:28-125`` y la
fila ``access_ir_config_parameter_system`` de
``odoo/addons/base/security/ir.model.access.csv:118``. Diseño:
``designs/basemodel-adoption-ir-config-parameter.md``.

*Métrica:* el tipo del modelo, lo que devuelven ``get_param``/``set_param``
y quién puede leer por el entorno.
*Ciega a:* el nombre de la clase y de la tabla, que siguen siendo los del
puerto (sucesor ``ir-config-parameter-class-and-table-0397``).
"""

import pytest
from django.contrib.auth import get_user_model

from addons.base.models import IrModelData, SystemParameter
from exceptions import AccessError
from orm.environments import Environment, sudo, user_scope
from orm.models import BaseModel
from orm.registry import MODELS_BY_NAME

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


def _user(login, *groups):
    with sudo():
        user = get_user_model().objects.create_user(
            login=login, password=None, name=login, group_ids=[])
    for xmlid in groups:
        group = MODELS_BY_NAME['res.groups'].objects.get(
            pk=IrModelData.objects.get(module='base', name=xmlid).res_id)
        user.group_ids.add(group)
    return user


def test_the_model_is_a_base_model():
    assert issubclass(SystemParameter, BaseModel)
    assert MODELS_BY_NAME['ir.config_parameter'] is SystemParameter


def test_get_param_returns_false_without_a_default():
    """``:60``: ``default=False``."""
    with Environment(None, 1, {}) as env:
        assert env['ir.config_parameter'].get_param('icp.absent') is False


def test_set_param_returns_false_for_a_new_key_and_the_old_value_after():
    """``:82-104``."""
    with Environment(None, 1, {}) as env:
        params = env['ir.config_parameter']
        assert params.set_param('icp.k', 'v1') is False
        assert params.set_param('icp.k', 'v2') == 'v1'
        assert params.get_param('icp.k') == 'v2'
        assert params.set_param('icp.k', False) == 'v2'
        assert params.get_param('icp.k') is False


def test_an_internal_user_cannot_read_without_sudo():
    """``:69``: ``self.browse().check_access('read')`` contra la fila del CSV
    que sólo admite ``group_system``."""
    user = _user('icp-internal', 'group_user')
    with user_scope(user.pk):
        params = Environment(uid=user.pk)['ir.config_parameter']
        with pytest.raises(AccessError):
            params.get_param('database.uuid')
        assert params.sudo().get_param('database.uuid')


def test_a_system_user_reads_without_sudo():
    user = _user('icp-system', 'group_user', 'group_system')
    with user_scope(user.pk):
        params = Environment(uid=user.pk)['ir.config_parameter']
        assert params.get_param('database.uuid')
