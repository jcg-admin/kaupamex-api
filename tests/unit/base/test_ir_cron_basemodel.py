"""``ir.cron`` como ``BaseModel``: la forma de escritura y de recordset de la
fuente (``odoo19c: odoo/addons/base/models/ir_cron.py``).

Diseño: ``designs/basemodel-adoption-ir-cron.md``.

*Métrica:* columnas, valores, excepciones y métodos que recoge
``ir.autovacuum``, sobre crons creados en el caso.
*Ciega a:* el contrato de cursor del runner, que queda con sucesor en el
diseño, y al candado tomado por otra conexión: aquí se mide el mapeo
``LockError`` → ``UserError``, no la concurrencia, que mide
``test_ir_cron_runner.py``.
"""
from datetime import timedelta

import pytest
from django.db import connection, transaction
from django.utils import timezone

from addons.base.models import IrActionsServer, IrCron, IrModel
from addons.base.models import ir_cron as ir_cron_module
from addons.base.models.ir_autovacuum import is_autovacuum
from addons.base.models.ir_cron import IrCronProgress, IrCronTrigger
from exceptions import LockError, UserError
from orm.environments import env

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


def _action(name='Tarea', model_name='res.partner', method_name='run'):
    return IrActionsServer.objects.create(
        name=name, model_id=IrModel._get(model_name),
        method_name=method_name, state='code')


@pytest.fixture
def crons(db):
    return env()['ir.cron'].sudo()


def _cron(name='Tarea'):
    return IrCron.objects.create(ir_actions_server=_action(name))


def test_cron_name_is_a_stored_column_following_the_action(crons):
    """``cron_name`` (``:109``, ``:129-132``) es una columna calculada que
    sigue al nombre de la acción delegada."""
    columns = {field.column for field in IrCron._meta.concrete_fields}
    assert 'cron_name' in columns
    cron = crons.browse(_cron('Primero').pk)
    assert cron.cron_name == 'Primero'
    cron.ir_actions_server.write({'name': 'Segundo'})
    cron.invalidate_recordset(['cron_name'])
    assert cron.cron_name == 'Segundo'
    assert IrCron.objects.get(pk=cron.id).cron_name == 'Segundo'


def test_search_orders_by_cron_name(crons):
    """``_order = 'cron_name, id'`` (``:100``) ordena por la columna."""
    late = _cron('ZZ tarea')
    early = _cron('AA tarea')
    found = crons.search([('id', 'in', [late.pk, early.pk])])
    assert found.ids == [early.pk, late.pk]


def test_create_marks_the_action_as_cron_usage(crons):
    """``create`` (``:134-140``) fija ``usage = 'ir_cron'`` en la acción."""
    action = _action('Por create')
    cron = crons.create({'ir_actions_server': action.pk})
    action.refresh_from_db()
    assert action.usage == 'ir_cron'
    assert cron.ir_actions_server.id == action.pk


def test_write_refuses_a_running_cron(crons, monkeypatch):
    """``write`` (``:697-708``): sin el candado, ``UserError``."""
    cron = crons.browse(_cron().pk)

    def locked(self, **kwargs):
        raise LockError('locked')

    monkeypatch.setattr(type(cron), 'lock_for_update', locked)
    with pytest.raises(UserError, match='currently being executed'):
        cron.write({'priority': 3})


def test_unlink_refuses_a_running_cron(crons, monkeypatch):
    """``_unlink_unless_running`` (``:710-719``) es un gancho
    ``@api.ondelete(at_uninstall=False)``."""
    assert getattr(IrCron._unlink_unless_running, '_ondelete', None) is False
    cron = crons.browse(_cron().pk)

    def locked(self, **kwargs):
        raise LockError('locked')

    monkeypatch.setattr(type(cron), 'lock_for_update', locked)
    with pytest.raises(UserError, match='currently being executed'):
        cron.unlink()


def test_a_queryset_delete_is_guarded_too(monkeypatch):
    """El colector corre ``@api.ondelete`` en un borrado de ``QuerySet``
    (``ir_model.py`` borra así los crons de un modelo)."""
    cron = _cron()

    def locked(self, **kwargs):
        raise LockError('locked')

    monkeypatch.setattr(IrCron, 'lock_for_update', locked)
    with pytest.raises(UserError, match='currently being executed'):
        IrCron.objects.filter(pk=cron.pk).delete()
    assert IrCron.objects.filter(pk=cron.pk).exists()


def test_default_get_fills_the_code_state():
    """``default_get`` (``:142-148``) recibe ``fields``."""
    assert env()['ir.cron'].default_get(['state'])['state'] == 'code'
    with env()['ir.cron'].with_context(default_state='object_write').env:
        assert env()['ir.cron'].default_get(['state'])['state'] == \
            'object_write'


def test_toggle_follows_the_domain(crons):
    """``toggle`` (``:721-733``) recibe un dominio de la fuente."""
    cron = crons.browse(_cron().pk)
    action_id = cron.ir_actions_server.id
    cron.toggle('ir.actions.server', [('id', '=', -1)])
    assert not IrCron.objects.get(pk=cron.id).active
    cron.toggle('ir.actions.server', [('id', '=', action_id)])
    assert IrCron.objects.get(pk=cron.id).active


def test_reschedule_methods_require_the_job(crons):
    """Los cuatro métodos de reprogramación (``:570-669``) son
    ``@api.model`` con ``job`` obligatorio: ni un registro cae a sí mismo."""
    cron = crons.browse(_cron().pk)
    for name in ('_clear_schedule', '_reschedule_later',
                 '_reschedule_asap'):
        with pytest.raises(TypeError):
            getattr(cron, name)()


def test_notify_progress_is_deprecated():
    """``_notify_progress`` (``:823``) lleva ``@api.deprecated``."""
    assert IrCron._notify_progress.__deprecated__ == \
        'Since 19.0, use _commit_progress'


def test_garbage_collectors_are_autovacuum():
    """``_gc_cron_triggers`` y ``_gc_cron_progress`` (``:906``, ``:929``)
    llevan ``@api.autovacuum``: sin la marca, ``ir.autovacuum`` no los
    llama."""
    assert is_autovacuum(IrCronTrigger._gc_cron_triggers)
    assert is_autovacuum(IrCronProgress._gc_cron_progress)


def test_trigger_gc_removes_old_triggers_of_inactive_crons(crons):
    """``_gc_cron_triggers`` (``:906-915``) sobre el recordset vacío."""
    cron = _cron()
    IrCron.objects.filter(pk=cron.pk).update(active=False)
    old = IrCronTrigger.objects.create(
        cron=cron, call_at=timezone.now() - timedelta(weeks=2))
    done, remaining = env()['ir.cron.trigger'].sudo()._gc_cron_triggers()
    assert done >= 1 and remaining is False
    assert not IrCronTrigger.objects.filter(pk=old.pk).exists()


def test_the_change_notice_is_registered_once(crons, monkeypatch):
    """``postcommit.add`` de la fuente es un conjunto: una sola
    notificación por transacción aunque ``write`` y ``save`` la pidan."""
    monkeypatch.setattr(ir_cron_module, 'NOTIFY_CRON_CHANGES', True)
    calls = []
    monkeypatch.setattr(IrCron, '_notifydb', classmethod(
        lambda cls: calls.append(1)))
    with transaction.atomic():
        cron = crons.browse(_cron().pk)
        cron.write({'nextcall': timezone.now()})
        crons.create({'ir_actions_server': _action('Otra').pk})
        notices = [func for _sids, func, _robust in connection.run_on_commit
                   if getattr(func, '_ir_cron_notify', False)]
        assert len(notices) == 1
