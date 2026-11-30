"""La lista negra de menús como punto de enganche (tarea #78).

Porta ``_load_menus_blacklist`` (``odoo19c: odoo/addons/base/models/
ir_ui_menu.py:209-211``, LGPL-3), que la fuente declara devolviendo ``[]`` y
consume en ``load_menus`` antes de filtrar por visibilidad (``:237-241``).

Enterprise 19 lo extiende **7 veces**, más que ningún otro símbolo de
``ir.ui.menu`` (:ref:`h-api-819`), y cada addon **suma** sus ids a los del
``super()``.

Desde la adopción de ``BaseModel`` la lista negra se descuenta donde la
fuente la descuenta —en ``load_menus``, cuya clave lleva ``self.env.uid``—
y no en ``_visible_menu_ids``, cuya clave es el conjunto de capacidades. Así
un veto calculado por usuario (``hr``) no contamina la entrada que comparten
los usuarios del mismo perfil.

El control que puede fallar
---------------------------

Sin el descuento en ``load_menus`` cae
``test_a_blacklisted_menu_is_not_loaded``; sin el ``clear_cache`` de
``write`` cae ``test_a_menu_write_invalidates_the_loaded_menus``.

*Métrica:* ids de ``load_menus`` y ``load_menus_tree`` con y sin veto.
*Ciega a:* un veto que cambie sin escribir ningún menú (un usuario que entra
en ``hr.group_hr_user``): la clave de ``load_menus`` no lo ve, igual que en
la fuente.
"""

import pytest

from addons.base.models.ir_ui_menu import IrUiMenu
from orm.environments import env

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


@pytest.fixture
def menus(db):
    env().registry.clear_cache()
    vetado = IrUiMenu.objects.create(
        name='Vetado', route='/vetado', sequence=1, key='test.vetado')
    otro = IrUiMenu.objects.create(
        name='Otro', route='/otro', sequence=2, key='test.otro')
    yield vetado, otro
    env().registry.clear_cache()


def _veto(monkeypatch, menu):
    monkeypatch.setattr(IrUiMenu, '_load_menus_blacklist',
                        lambda self: [menu.pk])


def test_the_hook_exists_and_is_empty_by_default(db):
    """≙ ``return []`` de la fuente: el punto existe y no veta nada."""
    assert env()['ir.ui.menu']._load_menus_blacklist() == []


def test_a_blacklisted_menu_is_not_loaded(menus, monkeypatch):
    """El veto gana a la capacidad en ``load_menus`` (``:237-241``), y no
    toca el conjunto visible que comparten los usuarios del perfil."""
    vetado, otro = menus
    model = env()['ir.ui.menu'].sudo()
    assert {vetado.pk, otro.pk} <= set(model.load_menus(False))

    _veto(monkeypatch, vetado)
    env().registry.clear_cache()
    loaded = model.load_menus(False)
    assert vetado.pk not in loaded
    assert otro.pk in loaded
    assert vetado.pk not in [menu.id for menu in model.load_menus_tree()]
    assert vetado.pk in model._visible_menu_ids(False)


def test_a_menu_write_invalidates_the_loaded_menus(menus, monkeypatch):
    """``write`` vacía las cachés del registro (``:158-162``): un veto nuevo
    llega a ``load_menus`` en cuanto se escribe un menú."""
    vetado, otro = menus
    model = env()['ir.ui.menu'].sudo()
    assert vetado.pk in model.load_menus(False)

    _veto(monkeypatch, vetado)
    assert vetado.pk in model.load_menus(False)  # memorizado

    model.browse(otro.pk).write({'sequence': 3})
    assert vetado.pk not in model.load_menus(False)
