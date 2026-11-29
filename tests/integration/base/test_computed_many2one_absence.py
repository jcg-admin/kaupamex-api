"""Many2one opcional sin columna: ausencia, valores y errores reales.

El dueño (``res.company``) es un modelo de Django y el comodelo
(``res.country``) un ``BaseModel``. La regla la fija el comodelo, como
``NonStoredMany2oneAccessor`` declara (``src/orm/fields.py:1508-1525``): sin
valor, el recordset vacío del comodelo, que es ``Many2one.convert_to_record``
de la fuente (``odoo19c: odoo/orm/fields_relational.py:354-358``); un id que no
existe es un ``browse`` perezoso y la falta se descubre al leer un campo
(``MissingError``), no al leer la relación.
"""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from addons.base.models import ResCompany, ResCountry, ResPartner
from addons.product.models.product_product import ProductProduct
from exceptions import MissingError
from orm.environments import sudo

pytestmark = [pytest.mark.integration, pytest.mark.django_db]


@pytest.fixture
def company():
    return ResCompany.objects.create(
        code='computed-country-empty',
        name='Computed country contract',
    )


def test_empty_computed_relation_does_not_look_up_a_false_primary_key(company):
    with CaptureQueriesContext(connection) as queries:
        assert company.country_id._name == 'res.country'
        assert company.country_id.ids == []
    assert len(queries) == 0


def test_computed_foreign_key_id_preserves_django_absence(company):
    with CaptureQueriesContext(connection) as queries:
        assert company.country_id_id is None
    assert len(queries) == 0


def test_related_code_of_an_empty_country_returns_the_field_empty_value(
    company,
):
    """El nulo de LECTURA de un ``Char`` es ``False``, no ``''``.

    ``convert_to_record(None)``
    (``odoo19c: odoo/orm/fields_textual.py:116-118``) sobre el registro
    vacío; el ``''`` es su ``falsy_value``, el vacío de una búsqueda
    (``:38``).
    """
    with CaptureQueriesContext(connection) as queries:
        assert company.country_code is False
        assert company.country_code is False
    assert len(queries) == 0


def test_explicit_constructor_none_is_readable_without_another_field_access():
    record = ResCompany(
        code='computed-country-constructor',
        country_id=None,
    )
    with CaptureQueriesContext(connection) as queries:
        assert record.country_id.ids == []
    assert len(queries) == 0


def test_valid_computed_reference_and_related_value_are_preserved(company):
    country = ResCountry.objects.create(code='XQ', name='Country contract')
    company.country_id = country

    with CaptureQueriesContext(connection) as queries:
        assert company.country_id is country
        assert company.country_id_id == country.pk
        assert company.country_code == 'XQ'
    assert len(queries) == 0


def test_real_missing_reference_still_raises_the_target_error(company):
    company.country_id_id = 2147483647

    country = company.country_id
    assert country.ids == [2147483647]
    with sudo(), pytest.raises(MissingError):
        _ = country.name


def test_raw_computed_id_change_invalidates_the_cached_relation(company):
    first = ResCountry.objects.create(code='XQ', name='First country')
    second = ResCountry.objects.create(code='XR', name='Second country')
    company.country_id = first
    assert company.country_id is first

    company.country_id_id = second.pk

    assert company.country_id.pk == second.pk
    assert company.country_code == 'XR'


def test_stored_required_relation_keeps_its_django_constraint():
    record = ProductProduct(product_tmpl_id=None)

    with pytest.raises(
        ProductProduct.product_tmpl_id.RelatedObjectDoesNotExist
    ):
        _ = record.product_tmpl_id


def test_wrong_comodel_assignment_is_not_suppressed(company):
    with pytest.raises(ValueError, match='ResCountry'):
        company.country_id = ResPartner(name='Wrong relation target')
