"""Las unidades que ``product.template`` lee de ``ir.config_parameter``.

≙ ``odoo19c: addons/product/models/product_template.py:354-402`` y sus
consumidores ``addons/stock/models/stock_package_type.py:12-16`` y
``addons/stock/models/stock_storage_category.py:36-37``. Diseño:
``designs/basemodel-adoption-ir-config-parameter.md``.

*Métrica:* la unidad que devuelve cada lector con el parámetro ausente y
con ``'1'``, comparada con ``IrModelData.ref`` de la unidad que la fuente
nombra.
*Ciega a:* la traducción del nombre de la unidad.
"""

import pytest

from addons.base.models import IrModelData
from addons.product.models.product_template import ProductTemplate
from addons.stock.models.stock_package_type import StockPackageType
from orm.environments import env

pytestmark = pytest.mark.django_db


def _ref(xmlid):
    return IrModelData.ref(xmlid, raise_if_not_found=False)


def _set(key, value):
    env()['ir.config_parameter'].sudo().set_param(key, value)


def test_weight_is_kilograms_unless_the_parameter_says_pounds():
    _set('product.weight_in_lbs', False)
    assert ProductTemplate._get_weight_uom_id_from_ir_config_parameter() \
        == _ref('uom.product_uom_kgm')
    _set('product.weight_in_lbs', '1')
    assert ProductTemplate._get_weight_uom_id_from_ir_config_parameter() \
        == _ref('uom.product_uom_lb')


def test_length_and_volume_follow_the_cubic_feet_parameter():
    _set('product.volume_in_cubic_feet', False)
    assert ProductTemplate._get_length_uom_id_from_ir_config_parameter() \
        == _ref('uom.product_uom_millimeter')
    assert ProductTemplate._get_volume_uom_id_from_ir_config_parameter() \
        == _ref('uom.product_uom_cubic_meter')
    _set('product.volume_in_cubic_feet', '1')
    assert ProductTemplate._get_length_uom_id_from_ir_config_parameter() \
        == _ref('uom.product_uom_foot')
    assert ProductTemplate._get_volume_uom_id_from_ir_config_parameter() \
        == _ref('uom.product_uom_cubic_foot')


def test_the_package_type_labels_are_the_template_names():
    """``stock_package_type.py:12-16``: los defaults delegan en
    ``product.template``."""
    _set('product.weight_in_lbs', '1')
    _set('product.volume_in_cubic_feet', '1')
    assert StockPackageType._get_default_weight_uom() == \
        ProductTemplate._get_weight_uom_name_from_ir_config_parameter()
    assert StockPackageType._get_default_length_uom() == \
        ProductTemplate._get_length_uom_name_from_ir_config_parameter()
    assert ProductTemplate._get_volume_uom_name_from_ir_config_parameter() \
        == str(_ref('uom.product_uom_cubic_foot'))
