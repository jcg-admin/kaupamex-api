"""``_activate_group_account_secured`` sobre ``res.groups`` de ``BaseModel``.

≙ ``_activate_group_account_secured``
(``odoo19c: addons/account/models/res_users.py:26-38``): cada grupo con
acceso implica ``account.group_account_secured`` mediante
``group.sudo()._apply_group``.

*Métrica:* los ``implied_ids`` de los dos grupos con acceso tras la llamada.
*Ciega a:* la siembra real de los grupos de contabilidad: el caso crea sus
propios grupos e identificadores externos.
"""
import pytest

from addons.account.models.res_users import _activate_group_account_secured
from addons.base.models.ir_model import IrModelData
from addons.base.models.res_groups import ResGroups
from orm.environments import env

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


def _seed(name):
    IrModelData.objects.filter(module='account', name=name).delete()
    group = ResGroups.objects.create(name=f'{name} prueba')
    IrModelData.objects.create(
        module='account', name=name, model='res.groups', res_id=group.pk)
    return group


def test_the_groups_with_access_imply_the_secured_group():
    secured = _seed('group_account_secured')
    readonly = _seed('group_account_readonly')
    invoice = _seed('group_account_invoice')
    _activate_group_account_secured(env()['res.groups'])
    groups = env()['res.groups'].sudo()
    assert secured.id in groups.browse(readonly.id).implied_ids.ids
    assert secured.id in groups.browse(invoice.id).implied_ids.ids
