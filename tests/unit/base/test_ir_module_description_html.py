"""``description_html`` de ``ir.module.module`` y su escritor de docutils.

≙ ``odoo19c: odoo/addons/base/models/ir_module.py:107-137,175-209,279``.
Diseño: ``designs/ir-module-description-html.md``.
"""

import pytest
from docutils.transforms import writer_aux

import modules.module
from addons.base.models.ir_module import MyFilterMessages, MyWriter
from orm.environments import Environment, sudo
from orm.utils import SUPERUSER_ID

pytestmark = [pytest.mark.unit]


def _module(**vals):
    with sudo():
        return Environment(uid=SUPERUSER_ID)['ir.module.module'].create(
            [{'shortdesc': 'D', **vals}])


def test_writer_transforms_are_the_source_ones():
    assert MyWriter().get_transforms() == [
        MyFilterMessages, writer_aux.Admonitions]


@pytest.mark.django_db
def test_rest_description_becomes_html_without_system_messages():
    module = _module(
        name='probe_desc_rest',
        description='Title\n=====\n\nBody text.\n\n`broken <\n')
    html = str(module.description_html)
    assert 'Body text.' in html
    assert 'System Message' not in html


@pytest.mark.django_db
def test_static_index_wins_and_relative_src_is_rewritten(
        monkeypatch, tmp_path):
    desc = tmp_path / 'probe_desc_mod' / 'static' / 'description'
    desc.mkdir(parents=True)
    (desc / 'index.html').write_text(
        '<div><p>From index</p><img src="shot.png"/></div>')
    monkeypatch.setattr(
        modules.module, 'ADDONS_PATHS',
        (*modules.module.ADDONS_PATHS, tmp_path))
    module = _module(name='probe_desc_mod', description='Ignored')
    html = str(module.description_html)
    assert 'From index' in html and 'Ignored' not in html
    assert '/probe_desc_mod/static/description/shot.png' in html


@pytest.mark.django_db
def test_a_module_without_index_or_description_gives_no_text():
    module = _module(name='probe_desc_empty')
    assert 'System Message' not in str(module.description_html)
    assert 'Ignored' not in str(module.description_html)
