"""``skip_auto_install`` y ``server_wide_modules`` en ``tools.config``.

≙ ``odoo19c: odoo/tools/config.py:30-31,237,249,663-668``. Las leen
``button_install`` y ``button_uninstall`` de ``ir.module.module``
(``odoo19c: odoo/addons/base/models/ir_module.py:435,670``). Diseño:
``designs/ir-module-button-family.md``.
"""

from django.test import override_settings

from tools import config


def test_skip_auto_install_is_off_by_default():
    """``my_default=False`` (``:237``)."""
    assert config.skip_auto_install() is False


@override_settings(SKIP_AUTO_INSTALL=True)
def test_skip_auto_install_reads_its_setting():
    assert config.skip_auto_install() is True


def test_server_wide_modules_default_to_the_source_list():
    """``DEFAULT_SERVER_WIDE_MODULES`` (``:30``)."""
    assert config.server_wide_modules() == ['base', 'rpc', 'web']


@override_settings(SERVER_WIDE_MODULES=['web_probe'])
def test_the_required_modules_are_prepended_when_missing():
    """``REQUIRED_SERVER_WIDE_MODULES`` se antepone uno a uno
    (``:665-668``): primero ``base``, después ``web`` delante de él.

    Qué lo haría fallar: anteponer en el orden de la lista o añadir al final.
    """
    assert config.server_wide_modules() == ['web', 'base', 'web_probe']


@override_settings(SERVER_WIDE_MODULES=[])
def test_an_empty_list_falls_back_to_the_default():
    """``if not self['server_wide_modules']`` (``:663-664``)."""
    assert config.server_wide_modules() == ['base', 'rpc', 'web']
