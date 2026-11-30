"""``res.currency`` como ``BaseModel``: la clase, ``decimal_places`` y la
escritura de la fuente (``odoo19c: odoo/addons/base/models/res_currency.py``).

Diseño: ``designs/basemodel-adoption-res-currency.md``.

*Métrica:* el valor almacenado de ``decimal_places``, la implicación del grupo
multi-moneda en ``base.group_user`` y la excepción del constraint, sobre
monedas creadas en el caso.
*Ciega a:* la tasa y su firma (``_get_rates``), que quedan con sucesor, y al
contenido de la caché ``stable``.
"""
import pytest

from addons.base.models import IrModelData, ResCompany, ResCurrency, ResGroups
from exceptions import UserError
from orm.environments import env

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


@pytest.fixture
def currencies(db):
    return env()['res.currency'].sudo()


def _groups():
    multi_id = IrModelData._xmlid_to_res_id('base.group_multi_currency')
    user_id = IrModelData._xmlid_to_res_id('base.group_user')
    if not multi_id or not user_id:
        pytest.skip('la siembra no dejó los dos xmlid')
    return multi_id, user_id


def _multi_currency_on():
    multi_id, user_id = _groups()
    group_user = ResGroups.objects.get(pk=user_id)
    return group_user.implied_ids.filter(pk=multi_id).exists()


def test_decimal_places_is_computed_on_create_and_follows_rounding(
        currencies):
    """``_compute_decimal_places`` (``:162-168``) con
    ``@api.depends('rounding')``: por el recordset, por ``objects.create`` y
    al reescribir ``rounding``."""
    currency = currencies.create({'name': 'XDA', 'symbol': 'D',
                                  'rounding': 0.001})
    assert currency.decimal_places == 3
    door = ResCurrency.objects.create(name='XDB', symbol='E', rounding='0.05')
    door.refresh_from_db()
    assert door.decimal_places == 2
    currency.write({'rounding': 1})
    # Del mismo recordset: sin ``@api.depends`` la caché conserva el 3.
    assert currency.decimal_places == 0
    assert ResCurrency.objects.get(pk=currency.id).decimal_places == 0


def test_decimal_places_follows_rounding_on_a_new_record(currencies):
    """Sin escritura ni ``save()``: en un registro de ``new()`` sólo
    ``@api.depends('rounding')`` invalida el valor calculado."""
    draft = currencies.new({'name': 'XDN', 'symbol': 'N', 'rounding': 0.001})
    assert draft.decimal_places == 3
    draft.rounding = 1
    assert draft.decimal_places == 0


def test_create_and_write_toggle_the_multi_currency_group(currencies):
    """``create`` (``:57-63``) y ``write`` de ``active`` (``:72-81``)
    derivan el grupo del conteo de monedas activas."""
    _groups()
    ResCurrency.objects.update(active=False)
    first = currencies.create({'name': 'XTA', 'symbol': 'A'})
    assert not _multi_currency_on()
    currencies.create({'name': 'XTB', 'symbol': 'B'})
    assert _multi_currency_on()
    first.write({'active': False})
    assert not _multi_currency_on()


def test_a_company_currency_cannot_be_deactivated(currencies):
    """``_check_company_currency_stays_active`` (``:108-118``): ``UserError``,
    salvo con ``force_deactivate`` en el contexto."""
    currency = currencies.create({'name': 'XCA', 'symbol': 'C'})
    ResCompany.objects.create(code='cur-guard', name='Cur Guard',
                              currency_id=currency.id)
    with pytest.raises(UserError):
        currency.write({'active': False})
    currency.with_context(force_deactivate=True).write({'active': False})
    assert not ResCurrency.objects.get(pk=currency.id).active


def test_round_requires_a_single_currency(currencies):
    """``round`` (``:216-229``) llama ``ensure_one``: un recordset vacío no
    redondea, lo rechaza."""
    with pytest.raises(ValueError):
        currencies.browse().round(1.005)
