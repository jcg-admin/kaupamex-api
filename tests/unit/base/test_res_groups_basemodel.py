"""``res.groups`` como ``BaseModel``: la clase, su escritura y sus
restricciones (``odoo19c: odoo/addons/base/models/res_groups.py``).

Diseño: ``designs/basemodel-adoption-res-groups.md``.

*Métrica:* las excepciones de ``write`` y de las restricciones, el orden de
``search`` y las aristas que dejan ``_apply_group``/``_remove_group``, sobre
grupos creados en el caso.
*Ciega a:* los campos calculados que siguen como propiedades y las columnas de
las tablas de relación, que quedan con sucesor.
"""
import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from addons.base.models.res_groups import ResGroups
from exceptions import UserError
from orm.commands import related_manager
from orm.environments import env

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


@pytest.fixture
def groups(db):
    return env()['res.groups'].sudo()


def test_writing_an_implication_runs_the_disjoint_check(groups):
    """``_check_disjoint_groups`` (``:82-86``) lo dispara ``write`` de
    ``implied_ids``: un usuario quedaría en dos tipos a la vez."""
    internal = groups.create({'name': 'Interno basemodel',
                              'user_type': ResGroups.USER_TYPE_INTERNAL})
    portal = groups.create({'name': 'Portal basemodel',
                            'user_type': ResGroups.USER_TYPE_PORTAL})
    bridge = groups.create({'name': 'Puente basemodel'})
    user = get_user_model().objects.create_user(login='rg-basemodel')
    related_manager(internal, 'user_ids').add(user)
    related_manager(bridge, 'user_ids').add(user)
    with pytest.raises(ValidationError):
        bridge.write({'implied_ids': [(4, portal.id)]})


def test_a_name_starting_with_a_dash_is_refused(groups):
    """``write`` (``:184-201``)."""
    group = groups.create({'name': 'Con guion basemodel'})
    with pytest.raises(UserError):
        group.write({'name': '-con guion'})


def test_search_orders_by_full_name(groups):
    """``_search`` (``:167-175``): ``full_name`` no tiene columna y se
    ordena en Python."""
    omega = groups.create({'name': 'Zeta basemodel'})
    alpha = groups.create({'name': 'Alfa basemodel'})
    found = groups.search([('id', 'in', [omega.id, alpha.id])],
                          order='full_name')
    assert found.ids == [alpha.id, omega.id]
    found = groups.search([('id', 'in', [omega.id, alpha.id])],
                          order='full_name DESC')
    assert found.ids == [omega.id, alpha.id]


def test_copy_names_the_duplicate(groups):
    """``copy_data`` (``:177-182``)."""
    group = groups.create({'name': 'Original basemodel'})
    assert group.copy().name == 'Original basemodel (copy)'


def test_apply_and_remove_group_write_the_implication(groups):
    """``_apply_group``/``_remove_group`` (``:308-320``) escriben
    ``implied_ids`` con ``Command``."""
    base = groups.create({'name': 'Base basemodel'})
    extra = groups.create({'name': 'Extra basemodel'})
    base._apply_group(extra)
    assert extra.id in base.implied_ids.ids
    base._remove_group(extra)
    assert extra.id not in groups.browse(base.id).implied_ids.ids
