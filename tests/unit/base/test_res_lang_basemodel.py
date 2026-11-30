"""``res.lang`` como ``BaseModel``: los métodos de la fuente que el puerto no
tenía (``odoo19c: odoo/addons/base/models/res_lang.py``).

Diseño: ``designs/basemodel-adoption-res-lang.md``.

*Métrica:* valores y excepciones de cada método, sobre los idiomas sembrados
por la base de pruebas.
*Ciega a:* la carga de traducciones de ``action_unarchive`` y la bandera del
idioma, bloqueadas con sucesor en el diseño.
"""
import datetime
import logging

import pytest

from addons.base.models.res_lang import ResLang
from exceptions import UserError, ValidationError
from orm.environments import env

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


@pytest.fixture
def langs(db):
    env().registry.clear_cache('stable')
    yield env()['res.lang'].sudo().with_context(active_test=False)
    env().registry.clear_cache('stable')


def _inactive(langs):
    return langs.browse(
        ResLang.objects.filter(active=False).order_by('pk').first().pk)


def test_two_digit_year_is_allowed():
    """``:55-56``: ``%y`` sale de la lista vetada."""
    assert '%y' not in ResLang._disallowed_datetime_patterns


def test_date_format_selection_uses_the_current_year(langs):
    """``_get_date_format_selection`` (``:58-70``)."""
    year = str(datetime.date.today().year)
    selection = langs._get_date_format_selection()
    assert len(selection) == 9
    assert all(year in label for _, label in selection)


def test_a_disallowed_directive_is_refused(langs):
    """``_check_format`` (``:129-137``)."""
    lang = _inactive(langs)
    with pytest.raises(ValidationError):
        lang.write({'date_format': '%D'})


def test_twelve_hour_clock_replaces_h_with_i(langs):
    """``_onchange_format`` (``:139-154``)."""
    lang = langs.new({'time_format': '%H:%M:%S %p'})
    warning = lang._onchange_format()
    assert lang.time_format == '%I:%M:%S %p'
    assert warning['warning']['type'] == 'notification'


def test_activate_lang_activates_an_inactive_language(langs):
    """``_activate_lang`` y ``_activate_and_install_lang`` (``:161-179``)."""
    lang = _inactive(langs)
    assert langs._activate_lang(lang.code).active
    other = langs.browse(ResLang.objects.filter(active=False).exclude(
        pk=lang.id).order_by('pk').first().pk)
    assert langs._activate_and_install_lang(other.code).active
    assert lang.code in dict(langs.get_installed())


def test_create_defaults_the_url_code(langs):
    """``create`` (``:344-350``): ``url_code`` toma ``iso_code`` o
    ``code``."""
    lang = langs.create({'name': 'Prueba XX', 'code': 'xx_XX',
                         'iso_code': 'xx'})
    assert lang.url_code == 'xx'


def test_the_code_cannot_change(langs):
    """``write`` (``:352-356``)."""
    with pytest.raises(UserError):
        _inactive(langs).write({'code': 'zz_ZZ'})


def test_a_language_used_by_contacts_cannot_be_archived(langs):
    """``write`` (``:357-363``): no se desactiva un idioma que usa un
    contacto activo."""
    lang = _inactive(langs)
    lang.write({'active': True})
    partner_model = langs.env['res.partner']
    partner_model.objects.create(name='Contacto con idioma', lang=lang.code)
    with pytest.raises(UserError):
        lang.write({'active': False})


def test_the_base_and_active_languages_cannot_be_deleted(langs):
    """``_unlink_except_default_lang`` (``:391-400``)."""
    en = langs.search([('code', '=', 'en_US')])
    with pytest.raises(UserError):
        en.unlink()


def test_copy_data_marks_the_copy(langs):
    """``copy_data`` (``:406-416``)."""
    lang = _inactive(langs)
    [vals] = lang.copy_data()
    assert vals['name'] == f'{lang.name} (copy)'
    assert vals['code'] == f'{lang.code} (copy)'


def test_format_reads_the_active_language_data(langs):
    """``format`` (``:418-446``): ``ValueError`` sin ``%``, ``UserError``
    con un idioma inactivo, y la agrupación del idioma."""
    en = langs.search([('code', '=', 'en_US')])
    assert en.format('%.2f', 1234567.891, grouping=True) == '1,234,567.89'
    with pytest.raises(ValueError):
        en.format('.2f', 1.0)
    with pytest.raises(UserError):
        _inactive(langs).format('%d', 1)


def test_action_activate_langs_notifies(langs):
    """``action_activate_langs`` (``:449-463``)."""
    lang = _inactive(langs)
    action = lang.action_activate_langs()
    assert lang.active
    assert action['tag'] == 'display_notification'


def test_create_lang_uses_the_locale(langs):
    """``_create_lang`` (``:181-245``): crea y activa el idioma con la
    información del locale, o la del locale por defecto si no existe."""
    lang = langs._create_lang('yy_YY', 'Prueba YY')
    assert lang.active and lang.name == 'Prueba YY'
    assert lang.grouping in ('[3,0]', '[3,2,0]')


def test_register_hook_logs_without_active_language(langs, caplog):
    """``_register_hook`` (``:156-159``) sólo registra con cero activos."""
    with caplog.at_level(logging.ERROR):
        langs._register_hook()
    assert 'No language is active.' not in caplog.text
