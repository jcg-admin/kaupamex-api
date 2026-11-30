"""``ir.ui.menu`` como ``BaseModel``: los métodos de la fuente sobre el
recordset (``odoo19c: odoo/addons/base/models/ir_ui_menu.py``).

Diseño: ``designs/basemodel-adoption-ir-ui-menu.md``.

*Métrica:* ids y estructuras que devuelven los métodos, sobre filas creadas
en el caso.
*Ciega a:* la forma del endpoint ``me/menu/``, que mide
``tests/integration/authz/test_me_menu.py``.
"""
import pytest

from addons.base.models.ir_ui_menu import (
    ANY_CAPABILITY,
    IrUiMenu,
    _capability_allows,
)
from exceptions import UserError, ValidationError
from orm.environments import env

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


@pytest.fixture
def menus(db):
    env().registry.clear_cache()
    model = env()['ir.ui.menu'].sudo()
    root = IrUiMenu.objects.create(name='Raíz', key='test.root', sequence=1)
    leaf = IrUiMenu.objects.create(
        name='Hoja', route='/hoja', key='test.leaf', parent=root, sequence=1)
    yield model, root, leaf
    env().registry.clear_cache()


def test_a_visible_leaf_drags_its_section(menus):
    """≙ ``:128-133``: un ítem con destino arrastra a sus ancestros; la
    sección no es visible por sí sola."""
    model, root, leaf = menus
    assert {root.pk, leaf.pk} <= model._visible_menu_ids(False)
    empty = IrUiMenu.objects.create(name='Vacía', key='test.empty')
    model.browse(leaf.pk).write({'sequence': 2})
    assert empty.pk not in model._visible_menu_ids(False)


def test_visible_ids_are_memorized_per_capability_set(menus):
    """``@ormcache`` sobre el conjunto de capacidades (``:74``): la segunda
    llamada no consulta; ``write`` la invalida (``:158-162``)."""
    model, root, leaf = menus
    first = model._visible_menu_ids(False)
    late = IrUiMenu.objects.create(
        name='Tarde', route='/tarde', key='test.late')
    # ``objects.create`` también vacía (``save``); se recalcula.
    assert late.pk in model._visible_menu_ids(False)
    assert model._visible_menu_ids(False) is model._visible_menu_ids(False)
    assert first != model._visible_menu_ids(False)


def test_unlink_promotes_the_direct_children(menus):
    """≙ ``unlink`` (``:179-188``): los hijos suben a la raíz antes de
    borrar, en lugar de chocar con el ``restrict`` del padre."""
    model, root, leaf = menus
    model.browse(root.pk).unlink()
    assert not IrUiMenu.objects.filter(pk=root.pk).exists()
    assert IrUiMenu.objects.get(pk=leaf.pk).parent_id is None


def test_a_parent_cycle_is_refused(menus):
    """Escribir un ciclo lo rechaza ``_parent_store_update`` antes que la
    restricción (``odoo19c: odoo/orm/models.py``, ``Recursion Detected.``);
    sobre un ciclo ya escrito, ``_check_parent_id`` (``:68-71``) da
    ``ValidationError``."""
    model, root, leaf = menus
    with pytest.raises(UserError):
        model.browse(root.pk).write({'parent': leaf.pk})
    IrUiMenu.objects.filter(pk=root.pk).update(parent=leaf.pk)
    with pytest.raises(ValidationError):
        model.browse(root.pk)._check_parent_id()


def test_get_user_roots_are_the_visible_roots(menus):
    """≙ ``get_user_roots`` (``:201-208``)."""
    model, root, leaf = menus
    roots = model.get_user_roots()
    assert root.pk in roots.ids
    assert leaf.pk not in roots.ids


def test_display_name_and_xmlids(menus):
    """``_compute_display_name`` (``:145-148``) usa el nombre completo, y
    ``_get_menuitems_xmlids`` (``:315-324``) devuelve ``key`` por id."""
    model, root, leaf = menus
    records = model.browse([root.pk, leaf.pk])
    assert model.browse(leaf.pk).display_name == 'Raíz/Hoja'
    assert records._get_menuitems_xmlids() == {
        root.pk: 'test.root', leaf.pk: 'test.leaf'}


def test_load_menus_root_lists_the_visible_roots(menus):
    """≙ ``load_menus_root`` (``:213-232``)."""
    model, root, leaf = menus
    data = model.load_menus_root()
    assert data['id'] is False
    assert root.pk in data['all_menu_ids']
    assert {menu['xmlid'] for menu in data['children']} >= {'test.root'}


def test_any_capability_opens_every_gate():
    """El superadmin no materializa sus capacidades: ``ANY_CAPABILITY``."""
    assert _capability_allows('orders', frozenset({ANY_CAPABILITY}))
    assert _capability_allows('orders', frozenset({'orders.view'}))
    assert not _capability_allows('orders', frozenset({'orders.edit'}))
    assert _capability_allows(None, frozenset())
