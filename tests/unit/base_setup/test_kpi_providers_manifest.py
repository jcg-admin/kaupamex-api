"""``_get_kpi_providers`` recorre ``Manifest.all_addon_manifests``.

≙ ``odoo19c: addons/base_setup/controllers/kpi.py:20-70``. Diseño:
``designs/manifest-consumers-kpi-webmanifest.md``.
"""
import logging

import pytest

from addons.base_setup.controllers import kpi
from modules.module import Manifest


class _FakeManifest(dict):
    """Manifiesto mínimo: un ``dict`` con el ``name`` del addon."""

    def __init__(self, name, **content):
        super().__init__(content)
        self.name = name


@pytest.fixture
def manifests(monkeypatch):
    """Sustituye el barrido de manifiestos y limpia la caché del módulo."""
    def install(items):
        monkeypatch.setattr(
            Manifest, 'all_addon_manifests', classmethod(lambda cls: items))
        kpi._get_kpi_providers.cache_clear()
    yield install
    kpi._get_kpi_providers.cache_clear()


def test_only_declared_providers_come_out_named_by_the_manifest(manifests):
    manifests([
        _FakeManifest('probe_without'),
        _FakeManifest(
            'base_setup',
            kpi_providers=['controllers.kpi:_get_kpi_providers']),
    ])
    [(name, provider, fn)] = kpi._get_kpi_providers()
    assert (name, provider) == (
        'base_setup', 'controllers.kpi:_get_kpi_providers')
    assert callable(fn)


def test_an_invalid_provider_is_logged_with_the_manifest_name(
        manifests, caplog):
    manifests([_FakeManifest('probe_bad', kpi_providers=['.rel:fn'])])
    with caplog.at_level(logging.WARNING, logger=kpi.__name__):
        assert kpi._get_kpi_providers() == ()
    assert "'probe_bad'" in caplog.text
