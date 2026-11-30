"""``res.users.apikeys`` sobre ``models.BaseModel``, con su seguridad.

≙ ``odoo19c: odoo/addons/base/models/res_users.py:1519-1523``,
``odoo/addons/base/security/ir.model.access.csv:92-93`` y
``base_security.xml:185-205``. Diseño:
``designs/basemodel-adoption-res-users-apikeys.md``.

*Métrica:* el tipo del modelo, las filas de ACL y de regla sembradas, y lo
que un usuario lee por el entorno.
*Ciega a:* los asistentes ``.description`` y ``.show``, que este árbol no
porta (sucesor #490).
"""

import pytest
from django.contrib.auth import get_user_model

from addons.base.models import IrModelAccess, IrModelData, IrRule
from addons.base.models.res_users import ResUsersApikeys
from exceptions import AccessError
from orm.environments import Environment, sudo, user_scope
from orm.models import BaseModel
from orm.registry import MODELS_BY_NAME

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


def _user(login, *groups):
    with sudo():
        user = get_user_model().objects.create_user(
            login=login, password=None, name=login, group_ids=[])
    for xmlid in groups:
        group = MODELS_BY_NAME['res.groups'].objects.get(
            pk=IrModelData.objects.get(module='base', name=xmlid).res_id)
        user.group_ids.add(group)
    return user


def _key(user, name):
    return ResUsersApikeys.objects.create(
        user=user, name=name, index='abcdef01', key='hash')


def test_the_model_is_a_base_model_with_its_description():
    assert issubclass(ResUsersApikeys, BaseModel)
    assert ResUsersApikeys.__dict__['_description'] == 'Users API Keys'
    assert MODELS_BY_NAME['res.users.apikeys'] is ResUsersApikeys


def test_the_acl_is_the_reference_csv():
    """``ir.model.access.csv:92-93``: lectura para interno y portal."""
    rows = {
        row.name: (row.group_id_id,
                   (row.perm_read, row.perm_write, row.perm_create,
                    row.perm_unlink))
        for row in IrModelAccess.objects.filter(
            model_id__model='res.users.apikeys')
    }
    assert set(rows) == {
        'API keys access employees', 'API keys access portal'}
    assert {perms for _group, perms in rows.values()} == {
        (True, False, False, False)}


def test_the_rules_are_the_reference_xml():
    """``base_security.xml:185-205``."""
    rules = {
        rule.name: rule.domain_force
        for rule in IrRule.objects.filter(model_name='res.users.apikeys')
    }
    assert rules == {
        "Public users can't interact with keys at all": '[(0, \'=\', 1)]',
        'Users can read and delete their own keys':
            "[('user_id', '=', user.id)]",
        'Administrators can view user keys to revoke them':
            "[(1, '=', 1)]",
    }


def test_an_internal_user_reads_only_its_own_keys():
    owner = _user('apikey-owner@kaupamex.test', 'group_user')
    other = _user('apikey-other@kaupamex.test', 'group_user')
    mine = _key(owner, 'mía')
    _key(other, 'ajena')
    with user_scope(owner.pk):
        found = Environment(uid=owner.pk)['res.users.apikeys'].search([])
    assert list(found.ids) == [mine.pk]


def test_the_administrator_reads_every_key():
    admin = _user('apikey-admin@kaupamex.test', 'group_user', 'group_system')
    first = _key(_user('apikey-a@kaupamex.test', 'group_user'), 'a')
    second = _key(_user('apikey-b@kaupamex.test', 'group_user'), 'b')
    with user_scope(admin.pk):
        found = Environment(uid=admin.pk)['res.users.apikeys'].search([])
    assert {first.pk, second.pk} <= set(found.ids)


def test_an_internal_user_cannot_write_its_keys():
    owner = _user('apikey-write@kaupamex.test', 'group_user')
    _key(owner, 'mía')
    with user_scope(owner.pk):
        keys = Environment(uid=owner.pk)['res.users.apikeys']
        with pytest.raises(AccessError):
            keys.check_access('write')
