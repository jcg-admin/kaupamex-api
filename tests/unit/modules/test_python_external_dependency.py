"""``check_python_external_dependency`` con el cuerpo de la fuente.

≙ ``odoo19c: odoo/modules/module.py:588-612``. Diseño:
``designs/check-python-external-dependency.md``.
"""

import pytest

from modules.module import MissingDependency, check_python_external_dependency


def test_an_installed_distribution_passes():
    check_python_external_dependency('requests')


def test_a_missing_distribution_names_the_dependency():
    """``:602-610``: ni distribución ni módulo importable."""
    with pytest.raises(MissingDependency) as raised:
        check_python_external_dependency('kaupamex-missing-pkg')
    assert raised.value.dependency == 'kaupamex-missing-pkg'
    assert 'not installed' in str(raised.value)


def test_an_unmet_version_specifier_is_a_mismatch():
    """``:611-612``. Qué lo haría fallar: comprobar sólo la presencia."""
    with pytest.raises(MissingDependency, match='version mismatch'):
        check_python_external_dependency('requests<1')


def test_a_marker_that_does_not_apply_is_ignored():
    """``:594-599``: el marcador no aplica, así que ni se busca."""
    check_python_external_dependency(
        'kaupamex-missing-pkg; python_version < "3"')


def test_an_invalid_specification_is_a_value_error():
    """``:589-593``."""
    with pytest.raises(ValueError, match='invalid external dependency'):
        check_python_external_dependency('requests[[')
