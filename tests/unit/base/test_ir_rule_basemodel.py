"""``ir.rule`` como ``BaseModel``: la clase y su camino de escritura
(``odoo19c: odoo/addons/base/models/ir_rule.py``).

Diseño: ``designs/basemodel-adoption-ir-rule.md``.

*Métrica:* dominios, valores y excepciones sobre reglas creadas en el caso,
por la API de recordset.
*Ciega a:* el contrato de evaluación (``_get_failing``, ``_compute_domain``
desde el entorno), que queda con sucesor en el diseño y mide
``test_ir_rule*.py``.
"""
import pytest
from django.core.exceptions import ValidationError

from addons.base.models import IrModel, ResCompany
from addons.base.models.ir_rule import IrRule
from addons.base.models.res_groups import ResGroups
from exceptions import AccessError
from orm.environments import env

pytestmark = [pytest.mark.unit, pytest.mark.django_db]

MODEL = 'res.company'
_CODES = ('rb_alfa', 'rb_beta')


@pytest.fixture
def rules(db):
    for code in _CODES:
        ResCompany.objects.create(code=code, name=code.title())
    env().registry.clear_cache()
    yield env()['ir.rule'].sudo()
    env().registry.clear_cache()


def _visible():
    q = IrRule._compute_domain(MODEL, mode='read', group_ids=())
    return set(ResCompany.objects.filter(code__in=_CODES)
               .filter(q._to_q(ResCompany)).values_list('code', flat=True))


def _vals(**overrides):
    vals = {'name': 'Regla de prueba', 'model_id': IrModel._get(MODEL).id,
            'domain_force': "[('code', '=', 'rb_alfa')]"}
    vals.update(overrides)
    return vals


def test_create_write_and_unlink_go_through_the_recordset(rules):
    """``create`` (``:190-196``), ``write`` (``:198-206``) y ``unlink``
    (``:185-188``) del recordset invalidan el dominio memorizado."""
    assert _visible() == set(_CODES)
    rule = rules.create(_vals())
    assert rule.model_name == MODEL
    assert _visible() == {'rb_alfa'}
    rule.write({'domain_force': "[('code', '=', 'rb_beta')]"})
    assert _visible() == {'rb_beta'}
    rule.unlink()
    assert _visible() == set(_CODES)


def test_a_rule_on_ir_rule_is_refused(rules):
    """``_check_model_name`` (``:58-62``)."""
    with pytest.raises(ValidationError):
        rules.create(_vals(model_id=IrModel._get('ir.rule').id,
                           domain_force=''))


def test_an_invalid_domain_is_refused_on_write(rules):
    """``_check_domain`` (``:64-74``)."""
    rule = rules.create(_vals())
    with pytest.raises(ValidationError):
        rule.write({'domain_force': "[('no_such_field', '=', 1)]"})


def test_global_follows_groups_on_several_records(rules):
    """``_compute_global`` (``:53-56``) recorre el recordset."""
    group = ResGroups.objects.create(name='Grupo de regla')
    first = rules.create(_vals(name='Primera'))
    second = rules.create(_vals(name='Segunda'))
    both = first | second
    assert all(rule['global'] for rule in both)
    second.write({'groups': [(6, 0, [group.pk])]})
    both._compute_global()
    assert [rule['global'] for rule in both] == [True, False]


def test_access_error_accepts_a_basemodel_recordset(rules):
    """``_make_access_error`` (``:208-268``) recibe un recordset del modelo
    protegido; ``BaseModel._fetch_field`` (``orm/models.py``) le pasa uno de
    ``BaseModel``."""
    langs = env()['res.lang'].sudo().with_context(active_test=False)
    records = langs.search([], limit=2)
    assert records
    error = IrRule._make_access_error('read', records)
    assert isinstance(error, AccessError)
    assert 'res.lang' in str(error)
