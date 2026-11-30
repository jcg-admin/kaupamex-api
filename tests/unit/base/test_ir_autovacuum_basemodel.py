"""``ir.autovacuum`` es ``BaseModel``.

≙ ``odoo19c: odoo/addons/base/models/ir_autovacuum.py:22-75``. Diseño:
``designs/basemodel-adoption-ir-autovacuum.md``.
"""

import pytest

from addons.base.models.ir_autovacuum import IrAutovacuum
from exceptions import AccessDenied
from orm.environments import context_scope, env, sudo
from orm.models import BaseModel

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


def test_the_model_is_a_basemodel_without_a_table():
    """``class IrAutovacuum(models.AbstractModel)`` (``:22``): sin tabla."""
    assert issubclass(IrAutovacuum, BaseModel)
    assert IrAutovacuum._meta.managed is False


def test_the_env_gives_a_recordset():
    """El cron ejecuta ``model._run_vacuum_cleaner()`` con
    ``model = env['ir.autovacuum']``."""
    assert isinstance(env()['ir.autovacuum'], IrAutovacuum)


def test_the_cleaner_refuses_without_cron_id():
    """``:31-32``: sin ``cron_id`` en el contexto, ``AccessDenied``."""
    with sudo(), pytest.raises(AccessDenied):
        env()['ir.autovacuum']._run_vacuum_cleaner()


def test_the_cleaner_refuses_a_non_admin():
    """``:31-32``: con ``cron_id`` pero sin administración,
    ``AccessDenied``."""
    with context_scope(cron_id=1), pytest.raises(AccessDenied):
        env()['ir.autovacuum']._run_vacuum_cleaner()


def test_the_signaling_sweep_is_an_instance_autovacuum():
    """``_gc_orm_signaling`` (``:63-75``) es de instancia y está marcado."""
    method = IrAutovacuum.__dict__['_gc_orm_signaling']
    assert not isinstance(method, classmethod)
    assert getattr(method, '_autovacuum', False)
