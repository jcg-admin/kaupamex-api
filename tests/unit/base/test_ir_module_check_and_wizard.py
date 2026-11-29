"""``_check`` y ``button_uninstall_wizard`` de ``ir.module.module``.

≙ ``odoo19c: odoo/addons/base/models/ir_module.py:683-694,894-897``.
Diseño: ``designs/ir-module-check-and-uninstall-wizard.md``.
"""

import logging

import pytest

from exceptions import AccessDenied
from orm.environments import Environment, sudo
from orm.utils import SUPERUSER_ID

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


def _modules():
    return Environment(uid=SUPERUSER_ID)['ir.module.module']


@pytest.fixture
def probe():
    with sudo():
        return _modules().create([{'name': 'probe_check_module',
                                   'shortdesc': 'Probe'}])


def test_check_warns_when_description_html_is_empty(caplog):
    """``description_html`` sólo queda vacío sin ``name``
    (``_get_desc``, ``odoo19c: ir_module.py:185-187``): una descripción vacía
    se renderiza igual a un ``<div class="document">`` (``:194-210``)."""
    with sudo():
        nameless = _modules().create([{'name': '', 'shortdesc': 'N'}])
    with caplog.at_level(logging.WARNING):
        nameless._check()
    assert 'module : description is empty!' in caplog.text


def test_check_is_silent_for_a_named_module_without_description(
        probe, caplog):
    """CONTROL, y conducta medida de la fuente: sin ``description`` el
    módulo con nombre tiene igualmente ``description_html``, así que no
    avisa. Qué lo haría fallar: comprobar ``description`` en vez de
    ``description_html``."""
    assert not probe.description
    with caplog.at_level(logging.WARNING):
        probe._check()
    assert 'description is empty' not in caplog.text


def test_the_uninstall_wizard_action_carries_the_ids(probe):
    with sudo():
        action = probe.button_uninstall_wizard()
    assert action == {
        'type': 'ir.actions.act_window',
        'target': 'new',
        'name': 'Uninstall module',
        'view_mode': 'form',
        'res_model': 'base.module.uninstall',
        'context': {'default_module_ids': probe.ids},
    }


def test_the_uninstall_wizard_requires_an_administrator(probe, user):
    with pytest.raises(AccessDenied):
        probe.with_user(user.pk).button_uninstall_wizard()
