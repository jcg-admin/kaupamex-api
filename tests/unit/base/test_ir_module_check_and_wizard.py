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


def test_check_warns_for_a_module_without_description(probe, caplog):
    """El módulo de prueba no tiene ``static/description/index.html`` ni
    ``description``: ``description_html`` queda vacío."""
    with caplog.at_level(logging.WARNING):
        probe._check()
    assert 'module probe_check_module: description is empty!' in caplog.text


def test_check_is_silent_with_a_description(probe, caplog):
    """CONTROL: con descripción no avisa. Qué lo haría fallar: avisar
    siempre."""
    probe.write({'description': 'A probe module.'})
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
