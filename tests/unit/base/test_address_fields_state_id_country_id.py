"""``state_id``/``country_id`` en partner, compañía y estado de país.

≙ ``odoo19c: odoo/addons/base/models/res_partner.py:267-269``,
``res_company.py:73-80,121-124,189-197`` y ``res_country.py:204``.
Diseño: ``designs/address-fields-state-id-country-id.md``.
"""

import pytest

from addons.base.models.res_company import ResCompany
from addons.base.models.res_country import ResCountry, ResCountryState
from addons.base.models.res_partner import ResPartner

pytestmark = [pytest.mark.unit]


def _field_names(model):
    return {f.name for f in model._meta.get_fields()}


def test_partner_declares_the_source_names_on_the_same_columns():
    names = _field_names(ResPartner)
    assert {'state_id', 'country_id'} <= names
    assert not {'state', 'country'} & names
    assert ResPartner._meta.get_field('state_id').column == 'state_id'
    assert ResPartner._meta.get_field('country_id').column == 'country_id'


def test_country_state_names_its_country_country_id():
    field = ResCountryState._meta.get_field('country_id')
    assert field.column == 'country_id'
    assert 'country' not in _field_names(ResCountryState)


def test_company_address_field_names_are_the_source_list():
    assert ResCompany._get_company_address_field_names() == [
        'street', 'street2', 'city', 'zip', 'state_id', 'country_id']


@pytest.mark.django_db
def test_partner_copy_keeps_the_state_as_the_source_does():
    country = ResCountry.objects.create(name='Probe Land', code='ZQ')
    state = ResCountryState.objects.create(
        name='Probe State', code='PS', country_id=country)
    partner = ResPartner.objects.create(
        name='Probe', state_id=state, country_id=country)
    values = partner.copy_data()
    assert values.get('state_id_id') == state.id
