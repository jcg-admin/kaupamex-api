"""``_get_scoped_app_name`` lee el manifiesto en disco.

≙ ``odoo19c: addons/web/controllers/webmanifest.py:169-173``. Diseño:
``designs/manifest-consumers-kpi-webmanifest.md``.
"""
import pytest

import modules.module
from addons.web.controllers.webmanifest import _get_scoped_app_name
from modules.module import Manifest


@pytest.fixture
def probe_addon(monkeypatch, tmp_path):
    """Un addon sólo en disco, sin fila en ``ir.module.module``."""
    addon = tmp_path / 'probe_scoped_app'
    addon.mkdir()
    (addon / '__manifest__.py').write_text("{'name': 'Probe Scoped App'}")
    monkeypatch.setattr(
        modules.module, 'ADDONS_PATHS',
        (*modules.module.ADDONS_PATHS, tmp_path))
    Manifest._get_manifest_from_addons.cache_clear()
    yield 'probe_scoped_app'
    Manifest._get_manifest_from_addons.cache_clear()


@pytest.mark.django_db
def test_the_name_comes_from_the_manifest_on_disk(probe_addon):
    assert _get_scoped_app_name(probe_addon) == 'Probe Scoped App'


@pytest.mark.django_db
def test_an_addon_without_manifest_gives_its_identifier():
    assert _get_scoped_app_name('probe_absent_addon') == 'probe_absent_addon'
