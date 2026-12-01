"""Los ayudantes de ``_check_multiwarehouse_group`` sobre ``res.groups``.

≙ ``group_user.write({'implied_ids': [(4|3, ...)]})`` y la lectura de
``group_user.implied_ids`` en ``_check_multiwarehouse_group``
(``odoo19c: addons/stock/models/stock_warehouse.py:322-336``).

*Métrica:* los identificadores externos implicados por ``base.group_user``
antes y después de encender y apagar un grupo.
*Ciega a:* el recuento de almacenes que decide encenderlo: el caso llama a
los ayudantes directamente.
"""
import pytest

from addons.base.models.ir_model import IrModelData
from addons.base.models.res_groups import ResGroups
from addons.stock.models.stock_warehouse import StockWarehouse
from orm.environments import env

pytestmark = [pytest.mark.unit, pytest.mark.django_db]

XML_ID = 'stock.group_prueba_implicado'


@pytest.fixture
def implied_group():
    with env()(su=True):
        group = ResGroups.objects.create(name='Implicado por interno')
        IrModelData.objects.create(
            module='stock', name='group_prueba_implicado',
            model='res.groups', res_id=group.pk)
        yield group


def test_turning_on_and_off_follows_base_group_user(implied_group):
    assert XML_ID not in StockWarehouse._implied_groups_of_base_user()
    StockWarehouse._set_implied_group(XML_ID, True)
    assert XML_ID in StockWarehouse._implied_groups_of_base_user()
    StockWarehouse._set_implied_group(XML_ID, False)
    assert XML_ID not in StockWarehouse._implied_groups_of_base_user()
