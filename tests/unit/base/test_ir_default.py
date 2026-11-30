"""Contrato de ``ir.default`` — ≙ ``odoo19c: odoo/addons/base/models/
ir_default.py:13-252``.

Diseño: ``designs/basemodel-adoption-ir-default.md``. Los casos usan campos
reales de ``res.partner``: ``set`` de la fuente rechaza un campo que el
modelo no declara, así que un campo inventado ya no es un default posible.

*Métrica:* lo que ``set``/``_get``/``_get_model_defaults`` devuelven por el
entorno, y las filas que quedan.
*Ciega a:* el respaldo de ``_get_field_column_fallbacks`` en una migración
real a ``company_dependent``, que ejercen las pruebas del ORM.
"""
import json

import pytest

from addons.base.models import IrDefault, ResCompany
from addons.base.models.ir_model import IrModelFields
from exceptions import ValidationError
from orm import registry
from orm.environments import Environment, sudo
from orm.models import BaseModel
from orm.utils import SUPERUSER_ID
from tests.factories.user_factory import UserFactory
from tools.cache import ormcache

pytestmark = [pytest.mark.unit, pytest.mark.django_db]

PARTNER = 'res.partner'


def _defaults(uid=SUPERUSER_ID, company_id=None):
    context = {'allowed_company_ids': [company_id]} if company_id else {}
    return Environment(uid=uid, su=True, context=context)['ir.default']


@pytest.fixture(autouse=True)
def clear_default_cache():
    registry.clear_cache('default')


def _company(code):
    with sudo():
        return ResCompany.objects.create(code=code, name=code)


# --- la cabecera -----------------------------------------------------------

def test_the_model_is_a_base_model_with_the_reference_header():
    assert issubclass(IrDefault, BaseModel)
    assert IrDefault._name == 'ir.default'
    assert IrDefault._description == 'Default Values'
    assert IrDefault._rec_name == 'field_id'
    assert IrDefault._allow_sudo_commands is False
    assert IrDefault._meta.db_table == 'ir_default'


def test_field_id_is_the_reference_foreign_key():
    field = IrDefault._meta.get_field('field_id')
    assert field.related_model is IrModelFields
    assert {f.name for f in IrDefault._meta.get_fields()} >= {
        'field_id', 'user_id', 'company_id', 'condition', 'json_value'}


# --- set / _get ------------------------------------------------------------

@pytest.mark.parametrize('field_name, value', [
    ('comment', 'texto'), ('color', 7), ('active', False)])
def test_set_and_get_round_trip(field_name, value):
    assert _defaults().set(PARTNER, field_name, value) is True
    assert _defaults()._get(PARTNER, field_name) == value


def test_get_without_a_default_is_none():
    assert _defaults()._get(PARTNER, 'comment') is None


def test_set_on_an_unknown_field_is_refused():
    with pytest.raises(ValidationError, match='Campo inválido'):
        _defaults().set(PARTNER, 'campo_que_no_existe', 1)


def test_set_out_of_integer_bounds_is_refused():
    with pytest.raises(ValidationError, match='fuera de rango'):
        _defaults().set(PARTNER, 'color', 2**31)


def test_setting_the_same_scope_again_replaces_the_row():
    _defaults().set(PARTNER, 'comment', 'uno')
    _defaults().set(PARTNER, 'comment', 'dos')
    rows = IrDefault.objects.filter(
        field_id__model=PARTNER, field_id__name='comment',
        user_id__isnull=True, company_id__isnull=True,
        condition__isnull=True)
    assert rows.count() == 1
    assert _defaults()._get(PARTNER, 'comment') == 'dos'


def test_user_id_true_is_the_current_user():
    user = UserFactory()
    _defaults(uid=user.pk).set(PARTNER, 'comment', 'mío', user_id=True)
    assert _defaults()._get(PARTNER, 'comment', user_id=user.pk) == 'mío'
    assert _defaults()._get(PARTNER, 'comment') is None


def test_company_id_scopes_the_default():
    company = _company('irdef-a')
    _defaults().set(PARTNER, 'comment', 'global')
    _defaults().set(PARTNER, 'comment', 'empresa', company_id=company.pk)
    assert _defaults()._get(PARTNER, 'comment',
                            company_id=company.pk) == 'empresa'
    assert _defaults()._get(PARTNER, 'comment') == 'global'


# --- _get_model_defaults ---------------------------------------------------

def test_it_is_memoized_with_the_reference_key():
    cache = IrDefault._get_model_defaults.__cache__
    assert isinstance(cache, ormcache)
    assert cache.args == ('self.env.uid', 'self.env.company_id',
                          'model_name', 'condition')


def test_it_returns_every_field_of_the_model():
    _defaults().set(PARTNER, 'comment', 'uno')
    _defaults().set(PARTNER, 'color', 2)
    assert _defaults()._get_model_defaults(PARTNER) == {
        'comment': 'uno', 'color': 2}


def test_the_user_default_wins_over_the_global_one():
    user, other = UserFactory(), UserFactory()
    _defaults().set(PARTNER, 'comment', 'global')
    _defaults().set(PARTNER, 'comment', 'usuario', user_id=user.pk)
    assert _defaults(uid=user.pk)._get_model_defaults(
        PARTNER)['comment'] == 'usuario'
    assert _defaults(uid=other.pk)._get_model_defaults(
        PARTNER)['comment'] == 'global'


def test_user_and_company_win_over_either_alone():
    """≙ ``ORDER BY d.user_id, d.company_id, d.id`` (``:196``): en
    PostgreSQL los ``NULL`` van al final en orden ascendente."""
    user = UserFactory()
    company = _company('irdef-b')
    _defaults().set(PARTNER, 'comment', 'global')
    _defaults().set(PARTNER, 'comment', 'usuario', user_id=user.pk)
    _defaults().set(PARTNER, 'comment', 'empresa', company_id=company.pk)
    _defaults().set(PARTNER, 'comment', 'ambos', user_id=user.pk,
                    company_id=company.pk)
    assert _defaults(uid=user.pk, company_id=company.pk)._get_model_defaults(
        PARTNER)['comment'] == 'ambos'


def test_the_condition_scopes_the_lookup():
    _defaults().set(PARTNER, 'comment', 'sin')
    _defaults().set(PARTNER, 'comment', 'con', condition='x=1')
    assert _defaults()._get_model_defaults(PARTNER) == {'comment': 'sin'}
    assert _defaults()._get_model_defaults(PARTNER, 'x=1') == {
        'comment': 'con'}


def test_writing_a_default_invalidates_what_was_memoized():
    _defaults().set(PARTNER, 'comment', 'primero')
    assert _defaults()._get_model_defaults(PARTNER)['comment'] == 'primero'
    _defaults().set(PARTNER, 'comment', 'segundo')
    assert _defaults()._get_model_defaults(PARTNER)['comment'] == 'segundo'


# --- _check_json_format ----------------------------------------------------

def _comment_field():
    return IrModelFields.objects.get(model=PARTNER, name='comment')


def test_a_malformed_json_is_rejected():
    with pytest.raises(ValidationError, match='Formato JSON'):
        _defaults().create({'field_id': _comment_field().pk,
                            'json_value': '{no es json}'})


def test_a_value_of_the_wrong_type_is_rejected():
    color = IrModelFields.objects.get(model=PARTNER, name='color')
    with pytest.raises(ValidationError, match='Valor inválido'):
        _defaults().create({'field_id': color.pk,
                            'json_value': '"no es entero"'})


# --- discard_values / discard_records --------------------------------------

def test_discard_values_deletes_only_the_listed_values():
    _defaults().set(PARTNER, 'comment', 'borrar')
    _defaults().set(PARTNER, 'color', 3)
    _defaults().discard_values(PARTNER, 'comment', ['borrar'])
    assert _defaults()._get(PARTNER, 'comment') is None
    assert _defaults()._get(PARTNER, 'color') == 3


def test_discard_records_deletes_the_many2one_default_of_the_record():
    city_model = Environment(uid=SUPERUSER_ID, su=True)['res.city']
    country = Environment(uid=SUPERUSER_ID, su=True)['res.country'].search(
        [], limit=1)
    city = city_model.create({'name': 'Ciudad descartada',
                              'country_id': country.id})
    _defaults().set(PARTNER, 'city_id', city.id)
    _defaults().set(PARTNER, 'color', city.id)
    _defaults().discard_records(city)
    assert _defaults()._get(PARTNER, 'city_id') is None
    # Mismo id, otro campo que no apunta a ``res.city``: se queda.
    assert _defaults()._get(PARTNER, 'color') == city.id


# --- _get_field_column_fallbacks -------------------------------------------

def test_field_column_fallbacks_map_every_company():
    one, two = _company('irdef-fb1'), _company('irdef-fb2')
    _defaults().set(PARTNER, 'comment', 'uno', company_id=one.pk)
    _defaults().set(PARTNER, 'comment', 'dos', company_id=two.pk)
    fallbacks = json.loads(
        _defaults()._get_field_column_fallbacks(PARTNER, 'comment'))
    assert fallbacks[str(one.pk)] == 'uno'
    assert fallbacks[str(two.pk)] == 'dos'


# --- create / write / unlink -----------------------------------------------

def test_write_and_unlink_invalidate_the_cache():
    _defaults().set(PARTNER, 'comment', 'x')
    row = _defaults().search([('field_id.name', '=', 'comment')])
    assert _defaults()._get_model_defaults(PARTNER)['comment'] == 'x'
    row.write({'json_value': '"y"'})
    assert _defaults()._get_model_defaults(PARTNER)['comment'] == 'y'
    row.unlink()
    assert 'comment' not in _defaults()._get_model_defaults(PARTNER)
