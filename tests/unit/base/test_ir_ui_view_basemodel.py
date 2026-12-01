"""``ir.ui.view`` como ``BaseModel``: la clase, su escritura y sus dos
restricciones (``odoo19c: odoo/addons/base/models/ir_ui_view.py``).

Diseño: ``designs/basemodel-adoption-ir-ui-view.md``.

*Métrica:* los valores escritos por ``create``/``write``, las excepciones de
las restricciones y la cascada de ``unlink``, sobre vistas creadas en el caso.
*Ciega a:* ``_check_xml``, el ``arch`` calculado y la caché de plantillas, que
quedan con sucesor.
"""
import pytest
from django.core.exceptions import ValidationError

from addons.base.models.ir_ui_view import IrUiView
from orm.environments import env

pytestmark = [pytest.mark.unit, pytest.mark.django_db]

FORM = '<form><field name="name"/></form>'
FORM_V2 = '<form><field name="login"/></form>'
PATCH = '<xpath expr="//field[@name=\'name\']" position="after"/>'


@pytest.fixture
def views(db):
    return env()['ir.ui.view'].sudo()


def _primary(views, **values):
    vals = {'name': 'basemodel primaria', 'model': 'res.partner',
            'arch_db': FORM}
    vals.update(values)
    return views.create(vals)


def test_create_infers_type_and_mode(views):
    """``create`` (``:592-642``): ``type`` del nodo raíz del arch y ``mode``
    de ``inherit_id`` (``_compute_defaults``, ``:562-568``)."""
    parent = _primary(views)
    assert parent.type == 'form'
    assert parent.mode == 'primary'
    child = views.create({'name': 'basemodel hija', 'model': 'res.partner',
                          'inherit_id': parent.id, 'arch_db': PATCH})
    assert child.type == 'form'
    assert child.mode == 'extension'


def test_a_recursive_inheritance_is_rejected(views):
    """``_check_000_inheritance`` (``:545-550``) con ``_has_cycle``."""
    parent = _primary(views)
    child = views.create({'name': 'basemodel ciclo', 'model': 'res.partner',
                          'inherit_id': parent.id, 'arch_db': PATCH})
    with pytest.raises(ValidationError):
        parent.write({'inherit_id': child.id, 'mode': 'primary'})


def test_write_keeps_the_previous_arch_unless_told_not_to(views):
    """``write`` (``:644-666``): ``arch_prev`` y ``arch_updated``; con
    ``no_save_prev`` no se guarda la copia."""
    view = _primary(views)
    view.write({'arch_db': FORM_V2})
    row = IrUiView.objects.get(pk=view.id)
    assert row.arch_prev == FORM
    assert row.arch_updated is True
    view.with_context(no_save_prev=True).write({'arch_db': FORM})
    assert IrUiView.objects.get(pk=view.id).arch_prev == FORM


def test_force_unlink_cascades_to_the_children(views):
    """``unlink`` (``:668-673``) con ``_force_unlink``."""
    parent = _primary(views)
    child = views.create({'name': 'basemodel cascada', 'model': 'res.partner',
                          'inherit_id': parent.id, 'arch_db': PATCH})
    parent.with_context(_force_unlink=True).unlink()
    assert not IrUiView.objects.filter(pk__in=[parent.id, child.id]).exists()


def test_the_root_of_a_primary_view_is_itself(views):
    """``root_view`` sube por ``inherit_id``: con la clase en ``BaseModel``
    el padre ausente es un recordset vacío, y el recorrido termina."""
    parent = _primary(views)
    child = views.create({'name': 'basemodel raíz', 'model': 'res.partner',
                          'inherit_id': parent.id, 'arch_db': PATCH})
    assert parent.root_view == parent
    assert child.root_view == parent
