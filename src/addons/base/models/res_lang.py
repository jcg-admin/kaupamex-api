"""``res.lang`` — idiomas/locales (Odoo ``base``).

Portación fiel de ``res_lang.py`` (Odoo 18/19). Catálogo de idiomas con su
locale, formatos de fecha/hora, separadores y agrupamiento numérico. Es config
de dominio (no framework-UI): da el control de localización que tiene Odoo
(``lang.grouping``, ``decimal_point``, ``week_start``), sobre Django.
"""

import ast
import locale
import logging
import re
from typing import Any

from django.apps import apps

import api
import fields
import models
from exceptions import UserError, ValidationError
from orm import registry
from orm.environments import env
from tools import config
from tools.cache import ormcache
from tools.misc import (
    DATETIME_FORMATS_MAP,
    OrderedSet,
    ReadonlyDict,
    get_iso_codes,
)
from tools.translate import _, get_locales, resetlocale

_logger = logging.getLogger(__name__)


class LangData(ReadonlyDict):
    """≙ ``LangData`` (``odoo19c: res_lang.py:18-32``): un ``dict`` que se lee
    como un registro de ``res.lang``. No puede guardar campos que se llamen
    como un método de ``dict``, como ``keys``."""

    __slots__ = ()

    def __bool__(self) -> bool:
        return bool(self.id)

    def __getattr__(self, name: str) -> Any:
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None


class LangDataDict(ReadonlyDict):
    """≙ ``LangDataDict`` (``:35-46``): :class:`LangData` por clave, con un
    ``LangData`` vacío —todo ``False``— para la clave que no está."""

    __slots__ = ()

    def __getitem__(self, key: Any) -> LangData:
        try:
            return self._data__[key]
        except KeyError:
            some_lang = next(iter(self.values()))
            return LangData(dict.fromkeys(some_lang, False))


class ResLang(models.BaseModel, models.RecordLoaderMixin):
    """``res.lang`` — idioma/locale con sus formatos de presentación.

    Porte de ``odoo19c: odoo/addons/base/models/res_lang.py`` sobre
    ``BaseModel`` (``designs/basemodel-adoption-res-lang.md``). Dos partes
    quedan bloqueadas por mecanismos que este árbol no tiene, cada una con su
    sucesor:

    - la carga de traducciones de :meth:`action_unarchive` necesita
      ``_update_translations`` (``ir-module-update-translations-0397``);
    - ``flag_image`` (``fields.Image``, ``:107``), ``flag_image_url`` y
      ``_compute_field_flag_image_url`` (``:99-108``) necesitan leer un
      binario guardado en ``ir.attachment``, que ``_field_read`` todavía no
      sabe hacer (``binary-attachment-read-0397``). Por eso
      :attr:`CACHED_FIELDS` no lleva ``flag_image_url``.
    """

    _name = 'res.lang'
    _description = "Languages"
    _order = "active desc,name"
    _allow_sudo_commands = False

    #: Las directivas que ``strftime`` no sabe devolver a ``strptime``, y que
    #: por eso no pueden aparecer en un formato de ``res.lang``
    #: (≙ ``odoo19c: res_lang.py:55-56``). Es la lista de claves del mapa, no
    #: sus valores, menos ``%y``, que la fuente admite.
    _disallowed_datetime_patterns = list(DATETIME_FORMATS_MAP)
    # this one is in fact allowed, just not good practice
    _disallowed_datetime_patterns.remove('%y')

    def _get_date_format_selection(self):
        """≙ ``_get_date_format_selection`` (``:58-70``)."""
        current_year = fields.Date.today().year
        return [
            ('%d/%m/%Y', '31/01/%s' % current_year),
            ('%m/%d/%Y', '01/31/%s' % current_year),
            ('%Y/%m/%d', '%s/01/31' % current_year),
            ('%d-%m-%Y', '31-01-%s' % current_year),
            ('%m-%d-%Y', '01-31-%s' % current_year),
            ('%Y-%m-%d', '%s-01-31' % current_year),
            ('%d.%m.%Y', '31.01.%s' % current_year),
            ('%m.%d.%Y', '01.31.%s' % current_year),
            ('%Y.%m.%d', '%s.01.31' % current_year),
        ]

    name = fields.Char(
        max_length=64, required=True,
        help_text='Nombre del idioma (Odoo name).'
    )
    code = fields.Char(
        # La unicidad la declara ``_code_uniq`` en ``Meta.constraints``, como
        # la fuente: es un objeto de tabla, no un atributo del campo.
        max_length=16, string='Locale Code', required=True,
        help='This field is used to set/get locales for user',
    )
    iso_code = fields.Char(
        max_length=16,
        blank=True,
        default='',
        string='ISO code',
        help='This ISO code is the name of po files to use for translations',
    )
    url_code = fields.Char(
        max_length=16, string='URL Code', required=True,
        help='The Lang Code displayed in the URL',
    )
    active = fields.Boolean(default=False, help_text='Odoo active.')
    direction = fields.Selection(
        [('ltr', 'Left-to-Right'), ('rtl', 'Right-to-Left')],
        max_length=3, required=True, default='ltr',
    )
    date_format = fields.Selection(
        selection=_get_date_format_selection, string='Date Format',
        max_length=32, required=True, default='%m/%d/%Y',
    )
    time_format = fields.Selection([
        ('%H:%M:%S', "13:00:00"),
        ('%I:%M:%S %p', " 1:00:00 PM"),
    ], string='Time Format', max_length=32, required=True,
        default='%H:%M:%S')
    week_start = fields.Selection([('1', 'Monday'),
                                   ('2', 'Tuesday'),
                                   ('3', 'Wednesday'),
                                   ('4', 'Thursday'),
                                   ('5', 'Friday'),
                                   ('6', 'Saturday'),
                                   ('7', 'Sunday')],
                                  string='First Day of Week', max_length=1,
                                  required=True, default='7')
    grouping = fields.Selection([
        ('[3,0]', 'International Grouping'),
        ('[3,2,0]', 'Indian Grouping'),
    ], string='Separator Format', max_length=16, required=True,
        default='[3,0]',
        help="The International Grouping will represent 123456789 to be "
             "123,456,789.00; The Indian Grouping will represent 123456789 "
             "to be 12,34,56,789.00")
    # ``trim=False`` de la fuente (``:96-97``): el ``Char`` de este árbol no
    # recorta nunca, así que conserva el espacio como la fuente lo pide.
    decimal_point = fields.Char(
        string='Decimal Separator', max_length=4, required=True,
        default='.',
    )
    thousands_sep = fields.Char(
        string='Thousands Separator', max_length=4, blank=True,
        default=',',
    )

    class Meta:
        db_table = 'res_lang'
        ordering = ['-active', 'name']
        verbose_name = 'Idioma'
        verbose_name_plural = 'Idiomas'
        constraints = [
            # Los tres ``models.Constraint`` de la fuente
            # (``odoo19c: res_lang.py:110-121``), con su nombre conservado.
            models.UniqueConstraint(
                fields=['name'],
                name='res_lang_name_uniq',
                violation_error_message=(
                    'The name of the language must be unique!'
                ),
            ),
            models.UniqueConstraint(
                fields=['code'],
                name='res_lang_code_uniq',
                violation_error_message=(
                    'The code of the language must be unique!'
                ),
            ),
            models.UniqueConstraint(
                fields=['url_code'],
                name='res_lang_url_code_uniq',
                violation_error_message=(
                    'The URL code of the language must be unique!'
                ),
            ),
        ]

    def __str__(self) -> str:
        return f'{self.name} ({self.code})'

    def save(self, *args, **kwargs):
        """Enganche de Django: vacía la familia ``stable`` al guardar, como
        el ``create``/``write`` de la fuente (``:346``, ``:388``), porque
        ``objects.create`` y ``save`` (datos de base, migraciones) persisten
        sin pasar por ellos. El ``unlink`` en masa lo cubre
        :func:`_clear_caches_after_unlink`."""
        super().save(*args, **kwargs)
        registry.registry_of_row(self).clear_cache('stable')

    @api.constrains('active')
    def _check_active(self):
        """≙ ``_check_active`` (``:123-127``): con el registro listo, al
        menos un idioma activo."""
        # do not check during installation
        if self.env.registry.ready and not self.search_count([]):
            raise ValidationError(_('At least one language must be active.'))

    @api.constrains('time_format', 'date_format')
    def _check_format(self):
        """≙ ``_check_format`` (``:129-137``)."""
        for lang in self:
            for pattern in lang._disallowed_datetime_patterns:
                if (lang.time_format and pattern in lang.time_format) or \
                        (lang.date_format and pattern in lang.date_format):
                    raise ValidationError(_(
                        'Invalid date/time format directive specified. '
                        'Please refer to the list of allowed directives, '
                        'displayed when you edit a language.'))

    @api.onchange('time_format', 'date_format')
    def _onchange_format(self):
        """≙ ``_onchange_format`` (``:139-154``): ``%H`` con ``%p`` pasa a
        ``%I`` y avisa."""
        warning = {
            'warning': {
                'title': _("Using 24-hour clock format with AM/PM can cause "
                           "issues."),
                'message': _("Changing to 12-hour clock format instead."),
                'type': 'notification'
            }
        }
        for lang in self:
            if (lang.date_format and "%H" in lang.date_format
                    and "%p" in lang.date_format):
                lang.date_format = lang.date_format.replace("%H", "%I")
                return warning
            if (lang.time_format and "%H" in lang.time_format
                    and "%p" in lang.time_format):
                lang.time_format = lang.time_format.replace("%H", "%I")
                return warning

    def _register_hook(self):
        """≙ ``_register_hook`` (``:156-159``)."""
        # check that there is at least one active language
        if not self.search_count([]):
            _logger.error("No language is active.")

    def _activate_lang(self, code):
        """ Activate languages — ≙ ``_activate_lang`` (``:161-169``).

        :param code: code of the language to activate
        :return: the language matching 'code' activated
        """
        lang = self.with_context(active_test=False).search(
            [('code', '=', code)])
        if lang and not lang.active:
            lang.write({'active': True})
        return lang

    def _activate_and_install_lang(self, code):
        """ Activate languages and update their translations — ≙
        ``_activate_and_install_lang`` (``:171-179``).

        :param code: code of the language to activate
        :return: the language matching 'code' activated
        """
        lang = self.with_context(active_test=False).search(
            [('code', '=', code)])
        if lang and not lang.active:
            lang.action_unarchive()
        return lang

    def _create_lang(self, lang, lang_name=None):
        """ Create the given language and make it active. — ≙
        ``_create_lang`` (``:181-245``). """
        # create the language with locale information
        fail = True
        iso_lang = get_iso_codes(lang)
        for ln in get_locales(lang):
            try:
                locale.setlocale(locale.LC_ALL, str(ln))
                fail = False
                break
            except locale.Error:
                continue
        if fail:
            lc = locale.getlocale()[0]
            msg = ('Unable to get information for locale %s. Information '
                   'from the default locale (%s) have been used.')
            _logger.warning(msg, lang, lc)

        if not lang_name:
            lang_name = lang

        def fix_xa0(s):
            """Fix badly-encoded non-breaking space Unicode character from
            locale.localeconv(), coercing to utf-8, as some platform seem to
            output localeconv() in their system encoding, e.g.
            Windows-1252"""
            if s == '\xa0':
                return '\xc2\xa0'
            return s

        def fix_datetime_format(format):
            """Python's strftime supports only the format directives
               that are available on the platform's libc, so in order to
               be 100% cross-platform we map to the directives required by
               the C standard (1989 version), always available on platforms
               with a C standard implementation."""
            # For some locales, nl_langinfo returns a D_FMT/T_FMT that
            # contains unsupported '%-' patterns, e.g. for cs_CZ
            format = format.replace('%-', '%')
            for pattern, replacement in DATETIME_FORMATS_MAP.items():
                format = format.replace(pattern, replacement)
            return str(format)

        def fix_grouping(grouping):
            grouping = str(grouping).replace(' ', '')

            if grouping in self._fields['grouping'].get_values(self.env):
                return grouping

            return '[3,0]'

        conv = locale.localeconv()
        lang_info = {
            'code': lang,
            'iso_code': iso_lang,
            'name': lang_name,
            'active': True,
            'date_format': fix_datetime_format(
                locale.nl_langinfo(locale.D_FMT)),
            'time_format': fix_datetime_format(
                locale.nl_langinfo(locale.T_FMT)),
            'decimal_point': fix_xa0(str(conv['decimal_point'])),
            'thousands_sep': fix_xa0(str(conv['thousands_sep'])),
            'grouping': fix_grouping(conv.get('grouping')),
        }
        try:
            return self.create(lang_info)
        finally:
            resetlocale()

    @api.model
    def install_lang(self):
        """ ≙ ``install_lang`` (``:247-266``): activa o crea el idioma de
        ``load_language`` y lo fija como idioma por defecto de los
        contactos.

        ``res.partner`` sigue siendo un modelo de Django: el contacto de la
        empresa se escribe con su ``save``.
        """
        # config['load_language'] is a comma-separated list or None
        lang_code = (config.get('load_language') or 'en_US').split(',')[0]
        lang = self._activate_lang(lang_code) or self._create_lang(lang_code)
        IrDefault = self.env['ir.default']
        default_value = IrDefault._get('res.partner', 'lang')
        if default_value is None:
            IrDefault.set('res.partner', 'lang', lang_code)
            # set language of main company, created directly by db bootstrap
            # SQL
            partner = self.env.company.partner
            if partner is not None and not partner.lang:
                partner.lang = lang_code
                partner.save(update_fields=['lang'])
        return True

    # ------------------------------------------------------------
    # cached methods for **active** languages
    # ------------------------------------------------------------
    @property
    def CACHED_FIELDS(self) -> OrderedSet:
        """ Return fields to cache for the active languages — ≙
        ``CACHED_FIELDS`` (``:274-283``).
        Please promise all these fields don't depend on other models and
        context and are not translated.
        Warning: Don't add method names of ``dict`` to CACHED_FIELDS for sake
        of the implementation of LangData
        """
        return OrderedSet([
            'id', 'name', 'code', 'iso_code', 'url_code', 'active',
            'direction', 'date_format', 'time_format', 'week_start',
            'grouping', 'decimal_point', 'thousands_sep'])

    @api.model
    def _get_data(self, **kwargs) -> LangData:
        """ Get the language data for the given field value in kwargs — ≙
        ``_get_data`` (``:285-299``).
        For example, get_data(code='en_US') will return the LangData
        for the res.lang record whose 'code' field value is 'en_US'

        :param dict kwargs: ``{field_name: field_value}``
                field_name is the only key in kwargs and in
                ``self.CACHED_FIELDS``
        :return: Valid LangData if (field_name, field_value) pair is for an
                **active** language. Otherwise, Dummy LangData which will
                return ``False`` for all ``self.CACHED_FIELDS``
        :raise: UserError if field_name is not in ``self.CACHED_FIELDS``
        """
        [[field_name, field_value]] = kwargs.items()
        return self._get_active_by(field_name)[field_value]

    @api.model
    def _lang_get(self, code: str):
        """ Return the language using this code if it is active — ≙
        ``_lang_get`` (``:301-303``)."""
        return self.browse(self._get_data(code=code).id)

    @api.model
    def _get_code(self, code: str):
        """ Return the given language code if active, else return ``False``
        — ≙ ``_get_code`` (``:305-307``)."""
        return self._get_data(code=code).code

    @api.model
    @api.readonly
    def get_installed(self) -> list[tuple[str, str]]:
        """ Return installed languages' (code, name) pairs sorted by name.
        — ≙ ``get_installed`` (``:309-313``)."""
        return [(code, data.name)
                for code, data in self._get_active_by('code').items()]

    @api.model
    @ormcache('field', cache='stable')
    def _get_active_by(self, field: str) -> LangDataDict:
        """ Return a LangDataDict mapping active languages' **unique**
        **required** ``self.CACHED_FIELDS`` values to their LangData. — ≙
        ``_get_active_by`` (``:315-330``).
        Its items are ordered by languages' names

        ``search_fetch`` es aquí un método de clase que lee el entorno del
        canal, así que el ``sudo()`` y el ``active_test`` de la fuente se
        aplican entrando en su entorno.
        """
        if field not in self.CACHED_FIELDS:
            raise UserError(_('Field "%s" is not cached', field))
        if field == 'code':
            langs = self.sudo().with_context(active_test=True)
            with langs.env:
                langs = langs.search_fetch(
                    [], list(self.CACHED_FIELDS), order='name')
                return LangDataDict({
                    lang.code: LangData(
                        {f: lang[f] for f in self.CACHED_FIELDS})
                    for lang in langs
                })
        return LangDataDict({data[field]: data
                             for data in self._get_active_by('code').values()})

    # ------------------------------------------------------------

    def action_unarchive(self):
        """≙ ``action_unarchive`` (``:334-342``).

        **Bloqueado a medias:** la fuente carga después las traducciones de
        los módulos instalados con ``_update_translations(active_lang)``, que
        a su vez necesita ``_load_module_terms`` y ``TranslationImporter``.
        Ninguno existe en este árbol (medido en el diseño); el idioma se
        activa y la carga queda para el sucesor
        ``ir-module-update-translations-0397``.
        """
        activated = self.filtered(lambda rec: not rec.active)
        res = super(ResLang, activated).action_unarchive()
        return res

    @api.model_create_multi
    @classmethod
    def create(cls, vals_list):
        """≙ ``create`` (``:344-350``)."""
        env().registry.clear_cache('stable')
        for vals in vals_list:
            if not vals.get('url_code'):
                vals['url_code'] = vals.get('iso_code') or vals['code']
        return super().create(vals_list)

    def write(self, vals):
        """≙ ``write`` (``:352-389``).

        ``res.users`` y ``res.partner`` son todavía modelos de Django: las
        tres comprobaciones de desactivación cuentan con sus gestores. El
        idioma de un usuario es el de su contacto, como el ``related`` de la
        fuente.
        """
        lang_codes = self.mapped('code')
        if 'code' in vals and any(code != vals['code']
                                  for code in lang_codes):
            raise UserError(_("Language code cannot be modified."))
        if vals.get('active') is False:
            users = apps.get_model('base', 'ResUsers')
            partners = apps.get_model('base', 'ResPartner')
            if users.objects.filter(
                    active=True, partner__lang__in=lang_codes).exists():
                raise UserError(_("Cannot deactivate a language that is "
                                  "currently used by users."))
            if partners.objects.filter(
                    active=True, lang__in=lang_codes).exists():
                raise UserError(_("Cannot deactivate a language that is "
                                  "currently used by contacts."))
            if users.objects.filter(partner__lang__in=lang_codes).exists():
                raise UserError(_("You cannot archive the language in which "
                                  "Odoo was setup as it is used by automated "
                                  "processes."))
            # delete linked ir.default specifying default partner's language
            self.env['ir.default'].discard_values(
                'res.partner', 'lang', lang_codes)

        res = super().write(vals)

        if vals.get('active'):
            # If we activate a lang, set it's url_code to the shortest version
            # if possible
            for long_lang in self.filtered(
                    lambda lang: '_' in lang.url_code):
                short_code = long_lang.code.split('_')[0]
                short_lang = self.with_context(active_test=False).search([
                    ('url_code', '=', short_code),
                ], limit=1)  # url_code is unique
                if (
                    short_lang
                    and not short_lang.active
                    # `code` should always be the long format containing `_`
                    # but there is a plan to change this in the future for
                    # `es_419`. This `and` is about not failing if it's the
                    # case one day.
                    and short_lang.code != short_code
                ):
                    short_lang.write({'url_code': short_lang.code})
                    long_lang.write({'url_code': short_code})

        self.env.flush_all()
        self.env.registry.clear_cache('stable')
        return res

    @api.ondelete(at_uninstall=True)
    def _unlink_except_default_lang(self):
        """≙ ``_unlink_except_default_lang`` (``:391-400``)."""
        for language in self:
            if language.code == 'en_US':
                raise UserError(_("Base Language 'en_US' can not be "
                                  "deleted."))
            ctx_lang = self.env.context.get('lang')
            if ctx_lang and (language.code == ctx_lang):
                raise UserError(_("You cannot delete the language which is "
                                  "the user's preferred language."))
            if language.active:
                raise UserError(_("You cannot delete the language which is "
                                  "Active!\nPlease de-activate the language "
                                  "first."))

    def unlink(self):
        """≙ ``unlink`` (``:402-404``)."""
        self.env.registry.clear_cache('stable')
        return super().unlink()

    def copy_data(self, default=None):
        """≙ ``copy_data`` (``:406-416``)."""
        default = dict(default or {})
        vals_list = super().copy_data(default=default)
        for record, vals in zip(self, vals_list):
            if "name" not in default:
                vals["name"] = _("%s (copy)", record.name)
            if "code" not in default:
                vals["code"] = _("%s (copy)", record.code)
            if "url_code" not in default:
                vals["url_code"] = _("%s (copy)", record.url_code)
        return vals_list

    def format(self, percent: str, value, grouping: bool = False) -> str:
        """ Format() will return the language-specific output for float
        values — ≙ ``format`` (``odoo19c: res_lang.py:418-446``).

        Aplica el especificador ``percent`` y localiza el resultado con los
        datos del idioma **activo** (:meth:`_get_data`): el separador
        decimal y, con ``grouping``, la agrupación de miles que el idioma
        declara (``[3,0]``, o ``[3,2,0]`` del sistema indio).
        """
        self.ensure_one()
        if percent[0] != '%':
            raise ValueError(_("format() must be given exactly one %char "
                               "format specifier"))

        formatted = percent % value

        data = self._get_data(id=self.id)
        if not data:
            raise UserError(_("The language %s is not installed.",
                              self.name))
        decimal_point = data.decimal_point
        # floats and decimal ints need special action!
        if grouping:
            lang_grouping, thousands_sep = (data.grouping,
                                            data.thousands_sep or '')
            eval_lang_grouping = ast.literal_eval(lang_grouping)

            if percent[-1] in 'eEfFgG':
                parts = formatted.split('.')
                parts[0] = intersperse(
                    parts[0], eval_lang_grouping, thousands_sep)[0]

                formatted = decimal_point.join(parts)

            elif percent[-1] in 'diu':
                formatted = intersperse(
                    formatted, eval_lang_grouping, thousands_sep)[0]

        elif percent[-1] in 'eEfFgG' and '.' in formatted:
            formatted = formatted.replace('.', decimal_point)

        return formatted

    def action_activate_langs(self):
        """ Activate the selected languages — ≙ ``action_activate_langs``
        (``:449-463``)."""
        self.action_unarchive()
        message = _("The languages that you selected have been successfully "
                    "installed. Users can choose their favorite language in "
                    "their preferences.")
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'target': 'new',
            'params': {
                'message': message,
                'type': 'success',
                'sticky': False,
                'next': {'type': 'ir.actions.act_window_close'},
            }
        }


def split(sequence, counts):
    """≙ ``split`` (``odoo19c: res_lang.py:465-499``).

    Parte ``sequence`` en tramos de los tamaños que ``counts`` enumera, con dos
    marcas especiales que el agrupamiento numérico necesita: ``0`` significa
    *«sigue repitiendo el último tamaño hasta agotar»* —que es lo que hace que
    ``[3, 0]`` agrupe de tres en tres sin declarar cuántos grupos hay— y ``-1``
    significa *«para aquí»*, es decir, no agrupes el resto.

    >>> split('hello world', [2, 3])
    ['he', 'llo', ' world']
    >>> split('hello world', [2, -1, 3])
    ['he', 'llo world']
    """
    res = []
    saved_count = len(sequence)  # el tamaño a repetir cuando llegue un cero
    for count in counts:
        if not sequence:
            break
        if count == -1:
            break
        if count == 0:
            while sequence:
                res.append(sequence[:saved_count])
                sequence = sequence[saved_count:]
            break
        res.append(sequence[:count])
        sequence = sequence[count:]
        saved_count = count
    if sequence:
        res.append(sequence)
    return res


INTERSPERSE_PAT = re.compile('([^0-9]*)([^ ]*)(.*)')


def intersperse(string, counts, separator=''):
    """≙ ``intersperse`` (``odoo19c: res_lang.py:503-513``).

    Inserta ``separator`` entre los tramos que ``counts`` define, **contando
    desde la derecha** — que es la única forma correcta para un número: los
    miles se agrupan desde el punto decimal hacia atrás, no desde el principio.
    De ahí las tres inversiones del cuerpo.

    El patrón separa la cadena en tres: lo que va antes del primer dígito (un
    signo, un símbolo de moneda), los dígitos, y el resto. Sólo se agrupa el
    tramo del medio.

    Devuelve ``(cadena, número_de_separadores_insertados)``, como la fuente.
    """
    left, rest, right = INTERSPERSE_PAT.match(string).groups()
    splits = split(rest[::-1], counts)
    res = separator.join(s[::-1] for s in reversed(splits))
    return left + res + right, max(len(splits) - 1, 0)


def _clear_caches_after_unlink(sender, instance, using, **kwargs):
    """≙ el vaciado de ``unlink`` en el registro de la base de la fila.

    Va en ``post_delete`` y no en ``delete()``: Django emite la señal también
    por cada fila de un ``QuerySet.delete()``, que no llama a ``delete()``.
    """
    registry.registry_of_row(instance, using).clear_cache('stable')


models.signals.post_delete.connect(
    _clear_caches_after_unlink, sender=ResLang,
    dispatch_uid='res_lang_unlink_caches')

