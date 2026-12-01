"""``get_related_views`` filtra por los grupos directos del usuario.

≙ ``get_related_views`` (``odoo19c: addons/html_editor/models/
ir_ui_view.py:426-439``): ``user_groups = set(self.env.user.group_ids)`` y
se quedan las vistas sin grupos o con algún grupo del usuario.

*Métrica:* las vistas que devuelve con un usuario dentro y fuera del grupo.
*Ciega a:* ``_views_get``, que se sustituye por una lista fija: aquí se mide
el filtro, no el recorrido de la jerarquía.
"""
from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model

from addons.html_editor.models.ir_ui_view import get_related_views
from orm.environments import env, user_scope

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


@pytest.fixture
def scenario():
    groups = env()['res.groups'].sudo()
    restricted = groups.create({'name': 'Editores de plantilla'})
    open_view = SimpleNamespace(name='abierta', groups=groups.browse())
    gated_view = SimpleNamespace(name='restringida', groups=restricted)
    owner = SimpleNamespace(
        _views_get=lambda key, bundles=False: [open_view, gated_view])
    return owner, restricted


def _names(views):
    return [view.name for view in views]


def test_a_member_sees_the_gated_view(scenario):
    owner, restricted = scenario
    user = get_user_model().objects.create_user(login='editor-plantilla')
    user.group_ids.add(restricted.id)
    with user_scope(user.pk):
        assert _names(get_related_views(owner, 'key')) == [
            'abierta', 'restringida']


def test_an_outsider_sees_only_the_open_view(scenario):
    owner, _restricted = scenario
    user = get_user_model().objects.create_user(login='ajeno-plantilla')
    with user_scope(user.pk):
        assert _names(get_related_views(owner, 'key')) == ['abierta']
