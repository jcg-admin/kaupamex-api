"""``ir.model.fields.selection`` sobre ``models.BaseModel``.

≙ ``odoo19c: odoo/addons/base/models/ir_model.py:1507-1846``. Diseño:
``designs/basemodel-adoption-ir-model-fields-selection.md``.

*Métrica:* el tipo del modelo, las filas que deja el reflejo por nombre,
las guardas de ``create``/``write`` y las filas de la víctima tras
renombrar o borrar un valor.
*Ciega a:* la recarga del registro (``_setup_models__``), que no tiene
receptor: el registro de Django se congela al importar.
"""

import pytest
from django.contrib.auth import get_user_model

from addons.base.models.ir_actions import IrActionsActWindow
from addons.base.models.ir_model import (
    IrModel,
    IrModelFields,
    IrModelFieldsSelection,
)
from exceptions import UserError
from orm.environments import Environment, context_scope, sudo, user_scope
from orm.model_classes import extend_selection_choices
from orm.models import BaseModel
from orm.utils import SUPERUSER_ID

pytestmark = [pytest.mark.unit, pytest.mark.django_db]

MODEL_LABEL = 'base.IrActionsActWindow'
FIELD_NAME = 'target'


def _selections():
    return Environment(uid=SUPERUSER_ID, su=True)['ir.model.fields.selection']


def _base_value(value):
    """Un valor de un campo base: nace manual y pasa a base por debajo."""
    model_row, _ = IrModel.objects.get_or_create(
        model=MODEL_LABEL, defaults={'name': 'Ventana de accion'})
    field_row = IrModelFields.objects.create(
        model=MODEL_LABEL, name=f'x_{FIELD_NAME}_{value}',
        field_description='Ventana destino', ttype='selection',
        state='manual', model_id=model_row)
    row = IrModelFieldsSelection.objects.create(
        field_id=field_row, value=value, name=value.title(), sequence=0)
    IrModelFields.objects.filter(pk=field_row.pk).update(
        name=FIELD_NAME, state='base')
    return _selections().browse(row.pk)


def _victim(target, name):
    return IrActionsActWindow.objects.create(
        name=name, type='ir.actions.act_window', res_model='base.ResPartner',
        target=target)


@pytest.fixture
def target(db):
    field = IrActionsActWindow._meta.get_field(FIELD_NAME)
    choices_before = list(field.choices)
    keys = ('ondelete', '_declared_selection')
    saved = {key: vars(field)[key] for key in keys if key in vars(field)}
    yield field
    field.choices = choices_before
    for key in keys:
        if key in saved:
            vars(field)[key] = saved[key]
        else:
            vars(field).pop(key, None)


def test_the_model_is_a_base_model_with_its_description():
    assert issubclass(IrModelFieldsSelection, BaseModel)
    assert IrModelFieldsSelection.__dict__['_description'] == \
        'Fields Selection'


def test_the_reflection_goes_by_model_name_through_the_environment():
    """≙ ``_reflect_selections(self, model_names)`` (``:1540``)."""
    selections = _selections()
    reflected = {'field_id__model': 'ir.actions.act_window',
                 'field_id__name': FIELD_NAME}
    # Las filas ya vienen reflejadas al construir la base: se retiran como
    # lo haría una desinstalación, para que el reflejo tenga que volver a
    # escribirlas.
    with sudo(), context_scope(module_uninstall=True):
        _selections().search(
            [('field_id.model', '=', 'ir.actions.act_window'),
             ('field_id.name', '=', FIELD_NAME)]).unlink()
    assert not IrModelFieldsSelection.objects.filter(**reflected).exists()
    selections._reflect_selections(['ir.actions.act_window'])
    values = set(IrModelFieldsSelection.objects.filter(
        **reflected,
    ).values_list('value', flat=True))
    assert {'current', 'new'} <= values


def test_create_on_a_base_field_is_refused(target):
    """≙ ``create`` (``:1665-1673``)."""
    field_row = _base_value('x_seed').field_id
    with pytest.raises(UserError, match='campo base'):
        _selections().create({'field_id': field_row.id, 'value': 'x_new',
                              'name': 'Nuevo'})


def test_write_by_a_non_admin_on_a_base_field_is_refused(target):
    """≙ ``write`` (``:1693-1698``)."""
    row = _base_value('x_guarded')
    with sudo():
        user = get_user_model().objects.create_user(
            login='selection-writer', password=None, name='x', group_ids=[])
    with user_scope(user.pk), pytest.raises(UserError, match='campo base'):
        row.with_env(Environment(uid=user.pk, su=True)).write(
            {'name': 'Otro'})


def test_renaming_a_stored_value_migrates_the_rows(target):
    """≙ el ``UPDATE`` de ``write`` (``:1700-1712``)."""
    extend_selection_choices(IrActionsActWindow, FIELD_NAME,
                             [('x_old', 'Viejo'), ('x_renamed', 'Nuevo')])
    row = _base_value('x_old')
    victim = _victim('x_old', 'Renombrada')
    row.write({'value': 'x_renamed'})
    victim.refresh_from_db()
    assert victim.target == 'x_renamed'


def test_unlink_applies_the_policy_before_deleting(target):
    """≙ ``unlink`` (``:1733-1746``): ``_process_ondelete`` primero."""
    extend_selection_choices(IrActionsActWindow, FIELD_NAME,
                             [('x_gone', 'Se va')],
                             ondelete={'x_gone': 'cascade'})
    row = _base_value('x_gone')
    victim = _victim('x_gone', 'Cae con el valor')
    with context_scope(module_uninstall=True):
        row.unlink()
    assert not IrActionsActWindow.objects.filter(pk=victim.pk).exists()
    assert not IrModelFieldsSelection.objects.filter(pk=row.id).exists()


def test_a_hand_unlink_of_a_base_value_is_refused(target):
    """≙ ``_unlink_if_manual`` con ``@api.ondelete(at_uninstall=False)``."""
    row = _base_value('x_by_hand')
    with pytest.raises(UserError, match='campo base'):
        row.unlink()
