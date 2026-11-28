"""``get_module_info`` y ``_get_icon_image`` de ``ir.module.module``.

≙ ``odoo19c: odoo/addons/base/models/ir_module.py:165-173,249-272,323-324``.
Diseño: ``designs/ir-module-icon-image.md``.
"""

import base64

import pytest

import modules.module
from addons.base.models.ir_module import IrModule
from modules.module import Manifest
from orm.environments import Environment, sudo
from orm.utils import SUPERUSER_ID

pytestmark = [pytest.mark.unit]


def test_get_module_info_resolves_a_name_to_its_manifest():
    info = IrModule.get_module_info('base')
    assert isinstance(info, Manifest) and info.name == 'base'


def test_get_module_info_returns_a_manifest_as_it_stands():
    manifest = Manifest.for_addon('base')
    assert IrModule.get_module_info(manifest) is manifest


def test_get_module_info_gives_empty_for_a_plain_dict():
    assert IrModule.get_module_info({'name': 'x'}) == {}


@pytest.mark.django_db
def test_icon_image_reads_the_icon_file(monkeypatch, tmp_path):
    """Ningún addon del árbol trae iconos, así que la raíz es temporal:
    ``_addons_paths`` lee ``modules.module.ADDONS_PATHS`` al llamar, y
    ``file_open`` sigue confinado a esas raíces."""
    icon = tmp_path / 'probe_icon_mod' / 'static' / 'description'
    icon.mkdir(parents=True)
    (icon / 'icon.png').write_bytes(b'\x89PNG-probe')
    monkeypatch.setattr(
        modules.module, 'ADDONS_PATHS',
        (*modules.module.ADDONS_PATHS, tmp_path))
    with sudo():
        module = Environment(uid=SUPERUSER_ID)['ir.module.module'].create(
            [{'name': 'base_icon_probe', 'shortdesc': 'I',
              'icon': '/probe_icon_mod/static/description/icon.png'}])
    assert module.icon_image == base64.b64encode(b'\x89PNG-probe')
    assert module.icon_flag == ''


@pytest.mark.django_db
def test_icon_image_without_icon_falls_back_to_the_base_icon():
    """Sin ``icon`` ni manifest, la ruta es la de ``base``; el árbol no la
    trae, y la lectura cae en ``OSError`` → ``''``, como en la fuente."""
    with sudo():
        module = Environment(uid=SUPERUSER_ID)['ir.module.module'].create(
            [{'name': 'no_manifest_icon', 'shortdesc': 'N'}])
    assert module.icon_image == ''


@pytest.mark.django_db
def test_icon_image_is_empty_for_a_missing_icon():
    with sudo():
        module = Environment(uid=SUPERUSER_ID)['ir.module.module'].create(
            [{'name': 'icon_missing', 'shortdesc': 'M',
              'icon': '/base/static/description/no_such_icon.png'}])
    assert module.icon_image == ''
