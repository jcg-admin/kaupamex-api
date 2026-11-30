"""``ir.model.access`` como ``BaseModel``: la clase, su escritura y los
nombres de la fuente (``odoo19c: odoo/addons/base/models/ir_model.py``).

Diseño: ``designs/basemodel-adoption-ir-model-access.md``.

*Métrica:* el conjunto de modelos permitidos y el aviso del permiso sin
grupo, sobre filas creadas en el caso para un modelo que la siembra no cubre.
*Ciega a:* la clave de caché desde el entorno, que queda con sucesor, y a la
composición con las reglas, que mide ``test_access_queryset.py``.
"""
import logging

import pytest
from django.contrib.auth import get_user_model

from addons.base.models.ir_model import IrModel, IrModelAccess
from orm.environments import env

pytestmark = [pytest.mark.unit, pytest.mark.django_db]

#: Sin fila de la siembra (``test_ir_model_access_check.py`` explica el
#: ancla).
MODEL_LABEL = 'ir.autovacuum'


@pytest.fixture
def accesses(db):
    IrModelAccess.call_cache_clearing_methods()
    yield env()['ir.model.access'].sudo()
    IrModelAccess.call_cache_clearing_methods()


@pytest.fixture
def user(db):
    return get_user_model().objects.create_user(
        login='acl-basemodel', password='AclPrueba123!')


def _model():
    row, _ = IrModel.objects.get_or_create(
        model=MODEL_LABEL, defaults={'name': 'Automatic Vacuum'})
    return row


def _vals(**overrides):
    vals = {'name': 'acl de prueba', 'model_id': _model().pk,
            'perm_read': True}
    vals.update(overrides)
    return vals


def test_check_honours_the_mode_keyword(accesses, user):
    """``check(model, mode=...)`` (``:2157-2173``): ``ir_actions`` lo llama
    con ``mode=``; el modo pedido es el que se responde."""
    accesses.create(_vals())
    assert IrModelAccess.check(MODEL_LABEL, mode='read',
                               raise_exception=False, user=user)
    assert not IrModelAccess.check(MODEL_LABEL, mode='write',
                                   raise_exception=False, user=user)


def test_create_write_and_unlink_clear_the_allowed_models(accesses, user):
    """``create``, ``write`` y ``unlink`` (``:2204-2222``) del recordset
    vacían el conjunto memorizado."""
    assert MODEL_LABEL not in IrModelAccess._get_allowed_models(
        'write', user=user)
    acl = accesses.create(_vals(perm_read=False, perm_write=True))
    assert MODEL_LABEL in IrModelAccess._get_allowed_models(
        'write', user=user)
    acl.write({'perm_write': False})
    assert MODEL_LABEL not in IrModelAccess._get_allowed_models(
        'write', user=user)
    acl.write({'perm_write': True})
    acl.unlink()
    assert MODEL_LABEL not in IrModelAccess._get_allowed_models(
        'write', user=user)


def test_a_queryset_delete_clears_the_allowed_models(accesses, user):
    """Un borrado en masa no pasa por ``unlink``: la señal vacía igual."""
    acl = accesses.create(_vals())
    assert MODEL_LABEL in IrModelAccess._get_allowed_models(
        'read', user=user)
    IrModelAccess.objects.filter(pk=acl.id).delete()
    assert MODEL_LABEL not in IrModelAccess._get_allowed_models(
        'read', user=user)


def test_a_grant_without_group_is_warned_once(accesses, caplog):
    """``create`` (``:2207-2213``) avisa una vez por permiso sin grupo."""
    with caplog.at_level(logging.WARNING):
        accesses.create(_vals(name='sin grupo', group_id=False))
    warnings = [record for record in caplog.records
                if 'sin grupo' in record.getMessage()]
    assert len(warnings) == 1
