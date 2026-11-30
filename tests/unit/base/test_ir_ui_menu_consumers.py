"""Los consumidores de ``ir.ui.menu`` en su forma de la fuente: las
extensiones de ``_load_menus_blacklist`` de ``hr`` y ``hr_recruitment``
(``self.env.user`` y ``super()``) y ``web.load_web_menus(self, debug)``.

Diseño: ``designs/basemodel-adoption-ir-ui-menu.md``.

*Métrica:* ids vetados y nodos devueltos, sobre filas creadas en el caso.
*Ciega a:* las ramas que dependen de grupos de RR.HH. sembrados (data).
"""
import pytest

from addons.base.models.ir_ui_menu import IrUiMenu
from orm.environments import env

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


@pytest.fixture
def model(db):
    env().registry.clear_cache()
    yield env()['ir.ui.menu'].sudo()
    env().registry.clear_cache()


def test_hr_and_recruitment_vetoes_add_up(model):
    """``hr`` veta el kanban de departamentos a quien no es gerente y
    ``hr_recruitment`` el de puestos a quien no entrevista; la base suma
    las dos (``extend_list``), como el ``super()`` de la fuente."""
    kanban = IrUiMenu.objects.create(
        name='Departamentos', route='/dep',
        key='hr.menu_hr_department_kanban')
    jobs = IrUiMenu.objects.create(
        name='Puestos', route='/jobs', key='hr.menu_view_hr_job')
    assert set(model._load_menus_blacklist()) == {kanban.pk, jobs.pk}


def test_a_missing_vetoed_menu_vetoes_nothing(model):
    """``env.ref(..., raise_if_not_found=False)``: sin la fila no hay veto."""
    assert model._load_menus_blacklist() == []


def test_load_web_menus_takes_the_route_of_the_first_child(model):
    """≙ ``load_web_menus`` (``odoo19c: web/models/ir_ui_menu.py:12-87``):
    una app sin destino propio toma el del primer descendiente que lo
    tenga."""
    app = IrUiMenu.objects.create(name='App', key='test.app', sequence=1)
    leaf = IrUiMenu.objects.create(
        name='Hoja', route='/hoja', key='test.app.leaf', parent=app)
    web_menus = model.load_web_menus(False)
    assert app.pk in web_menus['root']['children']
    assert web_menus[app.pk]['route'] == '/hoja'
    assert web_menus[app.pk]['appID'] == app.pk
    assert web_menus[leaf.pk]['xmlid'] == 'test.app.leaf'
