"""``get_values_from_terp`` y ``create`` de ``ir.module.module``.

≙ ``odoo19c: odoo/addons/base/models/ir_module.py:752-783``.
Diseño: ``designs/ir-module-terp-create.md``.
"""

import pytest

from addons.base.models import IrModelData
from addons.base.models.ir_module import IrModule
from orm.environments import Environment, sudo
from orm.utils import SUPERUSER_ID

pytestmark = [pytest.mark.unit]


def test_empty_manifest_maps_to_the_source_defaults():
    assert IrModule.get_values_from_terp({}) == {
        'description': '',
        'shortdesc': '',
        'author': 'Unknown',
        'maintainer': False,
        'contributors': False,
        'website': '',
        'license': 'LGPL-3',
        'sequence': 100,
        'application': False,
        'auto_install': False,
        'icon': False,
        'summary': '',
        'url': '',
        'to_buy': False,
    }


def test_full_manifest_maps_key_by_key():
    values = IrModule.get_values_from_terp({
        'name': 'Ventas',
        'description': '\n    Uno\n    Dos\n',
        'author': 'Odoo S.A.',
        'maintainer': 'Equipo',
        'contributors': ['Ana', 'Luis'],
        'website': 'https://example.com',
        'license': 'OEEL-1',
        'sequence': 7,
        'application': True,
        'auto_install': ['base'],
        'icon': '/sale/static/icon.png',
        'summary': 'Resumen',
        'live_test_url': 'https://demo.example.com',
    })
    assert values['description'] == '\nUno\nDos\n'
    assert values['shortdesc'] == 'Ventas'
    assert values['contributors'] == 'Ana, Luis'
    assert values['url'] == 'https://demo.example.com'
    assert values['auto_install'] is True
    assert values['sequence'] == 7
    assert values['to_buy'] is False


def test_url_takes_precedence_over_live_test_url():
    values = IrModule.get_values_from_terp(
        {'url': 'https://a', 'live_test_url': 'https://b'})
    assert values['url'] == 'https://a'


def test_get_values_from_terp_is_a_staticmethod():
    assert isinstance(IrModule.__dict__['get_values_from_terp'],
                      staticmethod)


@pytest.mark.django_db
def test_create_records_one_module_xmlid_per_module():
    with sudo():
        modules = Environment(uid=SUPERUSER_ID)['ir.module.module'].create([
            {'name': 'terp_mod_a', 'shortdesc': 'A'},
            {'name': 'terp_mod_b', 'shortdesc': 'B'},
        ])
    rows = IrModelData.objects.filter(
        module='base', name__in=['module_terp_mod_a', 'module_terp_mod_b'],
    ).order_by('name')
    assert [(r.name, r.model, r.res_id, r.noupdate) for r in rows] == [
        ('module_terp_mod_a', 'ir.module.module', modules[0].id, True),
        ('module_terp_mod_b', 'ir.module.module', modules[1].id, True),
    ]
