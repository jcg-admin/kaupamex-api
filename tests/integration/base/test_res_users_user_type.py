"""Tests — eje interno/portal/público de ``res.users``.

Verifica ``_is_internal()``/``_is_portal()``/``_is_public()``/``share``,
adaptación de ``_is_internal``/``_compute_share`` de la referencia
(``odoo19c: odoo/addons/base/models/res_users.py:460-464,1165-1179``) al
modelo ``user_type``-en-grupo de este árbol (``res_groups.py``).
"""

import pytest
from django.contrib.auth import get_user_model

from addons.base.models.ir_model import IrModelData
from addons.base.models.res_groups import ResGroups
from orm.commands import related_manager

User = get_user_model()


@pytest.fixture
def grupos(db):
    interno = ResGroups.objects.create(
        name='Internos', user_type=ResGroups.USER_TYPE_INTERNAL
    )
    portal = ResGroups.objects.create(
        name='Portal', user_type=ResGroups.USER_TYPE_PORTAL
    )
    public = ResGroups.objects.create(
        name='Público', user_type=ResGroups.USER_TYPE_PUBLIC
    )
    return interno, portal, public


def _user(login):
    # ``group_ids=[]``: la prueba elige los grupos; sin él, el default
    # (``_default_groups``) añade ``base.group_user``.
    return User.objects.create_user(login=login, group_ids=[])


class TestUserTypeAxis:

    def test_interno(self, grupos):
        interno, _p, _pu = grupos
        u = _user('empleado@kaupamex.mx')
        related_manager(interno, 'user_ids').add(u)
        assert u._is_internal() is True
        assert u._is_portal() is False
        # ``share`` sigue la regla literal de la fuente, ``base.group_user``
        # en la clausura, no el tipo del grupo (``res_users.py:459-464``).
        assert u.share is True
        related_manager(ResGroups.objects.get(pk=IrModelData._xmlid_to_res_id(
            'base.group_user', raise_if_not_found=True)), 'user_ids').add(u)
        assert u.share is False

    def test_portal(self, grupos):
        _i, portal, _pu = grupos
        u = _user('cliente@kaupamex.mx')
        related_manager(portal, 'user_ids').add(u)
        assert u._is_portal() is True
        assert u._is_internal() is False
        assert u.share is True

    def test_public(self, grupos):
        _i, _p, public = grupos
        u = _user('anon@kaupamex.mx')
        related_manager(public, 'user_ids').add(u)
        assert u._is_public() is True
        assert u.share is True

    def test_sin_grupo_de_tipo_es_share(self, db):
        # Sin ningún grupo de tipo, share=True (todo lo no-interno, ≙
        # _compute_share de la referencia).
        u = _user('sin-grupo@kaupamex.mx')
        assert u._is_internal() is False
        assert u.share is True
