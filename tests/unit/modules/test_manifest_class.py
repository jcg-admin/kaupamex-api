"""La clase ``Manifest`` completa de ``odoo/modules/module.py``.

≙ ``odoo19c: odoo/modules/module.py:52-54,177-337,380-396``.
Diseño: ``designs/modules-manifest-class.md``.
"""

import os

import pytest

from modules.module import (MODULE_NAME_RE, README, Manifest,
                            get_module_icon)

pytestmark = [pytest.mark.unit]


def test_module_constants_are_the_source_ones():
    assert MODULE_NAME_RE.pattern == r'^\w{1,256}$'
    assert README == ['README.rst', 'README.md', 'README.txt', 'README']


def test_for_addon_finds_base_and_rejects_bad_or_absent_names():
    base = Manifest.for_addon('base')
    assert isinstance(base, Manifest) and base.name == 'base'
    assert Manifest.for_addon('no such/name') is None
    assert Manifest.for_addon('zz_absent_addon', display_warning=False) is None


def test_derived_values_of_base():
    base = Manifest.for_addon('base')
    assert base.addons_path == os.path.dirname(base.path)
    assert base['addons_path'] == base.addons_path
    assert base.version.count('.') >= 3
    assert base.icon.endswith('.png')
    assert repr(base) == 'Manifest(base)'
    assert bool(base) is True


def test_iteration_adds_the_derived_keys_once():
    base = Manifest.for_addon('base')
    keys = list(base)
    for key in ('description', 'icon', 'addons_path', 'version',
                'static_path'):
        assert keys.count(key) == 1
    assert len(base) == len(keys)


def test_raw_value_and_getitem_return_copies():
    base = Manifest.for_addon('base')
    depends = base.raw_value('depends')
    depends.append('mutated')
    assert 'mutated' not in base['depends']


def test_all_addon_manifests_is_sorted_and_contains_base():
    manifests = Manifest.all_addon_manifests()
    names = [m.name for m in manifests]
    assert names == sorted(names)
    assert 'base' in names


def test_constructor_requires_an_absolute_valid_path(tmp_path):
    with pytest.raises(AssertionError):
        Manifest(path='relative/x', manifest_content={})
    with pytest.raises(FileNotFoundError):
        Manifest(path=str(tmp_path / 'bad-name'), manifest_content={})


def test_get_module_icon_falls_back_to_the_description_icon():
    assert get_module_icon('zz_absent_addon').endswith(
        'base/static/description/icon.png')
