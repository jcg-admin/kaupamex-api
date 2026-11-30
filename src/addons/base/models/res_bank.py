"""``res.bank`` — instituciones bancarias (Odoo ``base``).

Adaptación de ``odoo/addons/base/models/res_bank.py`` (Odoo Community, LGPL-3)
— atribución y aviso de licencia preservados (DEC-KX-03). El banco como
institución (con su BIC/SWIFT y dirección), distinto de la cuenta bancaria
(``res.partner.bank``, cuya validación IBAN vive en el addon ``base_iban``).

Cross-app: ``country`` → ``base.ResCountry``; ``state`` →
``base.ResCountryState``.

Ningún ``Char`` de aquí lleva tope
===================================

Los **6** ``fields.Char`` de ``odoo19c: odoo/addons/base/models/res_bank.py``
declarados en ``ResBank`` se escriben sin tamaño, así que la columna es un
``varchar`` sin límite. Los nuestros llevaban topes inventados —``name`` 128,
``bic`` 16, ``street`` 128, ``zip`` 24, ``email`` 254, ``phone`` 32— que la
fuente no impone.

Es el mismo defecto que :ref:`h-api-750` corrigió en ``ir_module.py``, en otro
archivo: el tope no se sube, se **retira**, porque este stack expresa
exactamente lo que la referencia tiene
(``supports_unlimited_charfield = True`` en el backend PostgreSQL de Django 6).

El de ``bic`` era el más peligroso de los seis: un BIC son 8 u 11 caracteres,
así que 16 parece holgado — hasta que alguien guarda uno con separadores o un
identificador local que no es BIC. El tope arbitrario no protege de nada; sólo
espera para truncar.

Los cuatro ``related`` de este archivo, ya declarados (#252)
==========================================================

La referencia declara aquí cuatro proyecciones de un join, ninguna con
``store``: ``ResBank.country_code`` (``odoo19c: res_bank.py:29``),
``ResPartnerBank.bank_name`` (``:97``), ``bank_bic`` (``:98``) y
``country_code`` (``:102``). Las cuatro están declaradas.

Esta sección decía que se omitían, con una razón que la propia referencia
refutaba: *«un ``related`` almacenado es una copia que puede divergir del
original»*. Eso describe ``store=True``, y la fuente los declara **sin store**
— se calculan al leer, no se copian. Medido sobre los 120 addons que este
árbol porta, la inmensa mayoría de los ``related=`` declarados **no lleva
store** — el reparto lo publica ``python3 scripts/census_related_fields.py``,
que no se transcribe aquí porque crece con la referencia. La razón retirada no
aplicaba a ninguno de ellos (:ref:`h-api-974`, :ref:`h-api-977`).

Lo que se perdía al navegar la FK a mano (``cuenta.bank.country.code``) no era
el valor sino la **búsqueda**: la fuente hace buscable un ``related`` cableando
``self.search = self._search_related`` en ``setup_related``
(``odoo19c: fields.py:637``). Con el mecanismo cableado al arranque, filtrar
por ``country_code`` emite el dominio sobre la cadena.

``res.partner.bank`` — la cuenta, en este mismo archivo (#118)
===============================================================

La referencia declara **las dos clases aquí**: ``odoo19c:
odoo/addons/base/models/res_bank.py`` tiene ``ResBank`` (:16) y
``ResPartnerBank`` (:73), y **no existe** ningún
``base/models/res_partner_bank.py``.
Aquí la cuenta vivía en un archivo propio con ese nombre — el defecto de
:ref:`h-api-578`, agravado porque el nombre ya significa otra cosa un addon más
allá: ``account`` y ``hr`` sí declaran ``res_partner_bank.py``, y ahí aloja su
*extensión*, no la clase base.

Lo que bloqueaba el movimiento era la migración
``0021_alter_respartnerbank_acc_type``, que importaba el módulo viejo por su
ruta para resolver ``_supported_account_types``. Se resolvió actualizando esa
referencia al módulo nuevo: en PostgreSQL ``choices`` es validación, no DDL,
así
que el estado de la base no cambia — lo verifica
``makemigrations base --check --dry-run``.

Divergencia declarada (DEC-KX-03)
==================================

**``company_id`` de la cuenta no se declara.** La referencia lo deriva:
``company_id = related='partner_id.company_id'`` (``odoo19c:
res_bank.py:101``), y el ``res.partner`` del puerto no tiene ``company_id``
(la fuente lo declara en ``odoo19c: res_partner.py:285``). Es un bloqueo
medido, no una elección: el sucesor ``res-partner-company-id-0397`` porta el
campo del contacto y, con él, este ``related`` y el filtro de empresa de
:meth:`ResPartnerBank._find_or_create_bank_account`. Diseño:
``designs/basemodel-adoption-res-bank.md``.

``acc_type`` y ``color`` son ``compute`` sin ``store``, como en la fuente
(``:89``, ``:104``): ya no ocupan columna.
"""

import api
import fields
import models
from exceptions import UserError
from orm.environments import env
from orm.models import search_display_name
from tools.misc import clean_context
from tools.translate import _

from addons.base.models.res_country import ResCountry, ResCountryState
from addons.base.models.timestamped_mixin import TimeStampedModel


def sanitize_account_number(acc_number):
    """≙ ``sanitize_account_number`` (``odoo19c: res_bank.py:10-13``).

    Deja sólo alfanuméricos y en mayúsculas: ``ES91 2100 0418 45`` y
    ``es9121000418-45`` son la misma cuenta. La fuente devuelve ``False``
    para un número vacío; aquí ``''``, que es el vacío de una columna
    ``Char`` sin ``null``.
    """
    if not acc_number:
        return ''
    return ''.join(ch for ch in acc_number if ch.isalnum()).upper()


class ResBank(models.BaseModel, TimeStampedModel):
    """``res.bank`` — ≙ ``odoo19c: res_bank.py:16-70``."""

    _name = 'res.bank'
    _description = 'Bank'
    _order = 'name, id'
    _rec_names_search = ['name', 'bic']

    name = fields.Char(required=True)
    street = fields.Char(blank=True, default='')
    street2 = fields.Char(blank=True, default='')
    zip = fields.Char(blank=True, default='')
    city = fields.Char(blank=True, default='')
    state = fields.Many2one(
        ResCountryState, string='Fed. State', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='banks',
        domain="[('country_id', '=?', country)]")
    country = fields.Many2one(
        ResCountry, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='banks')
    country_code = fields.Char('Country Code', related='country.code')
    email = fields.Char(blank=True, default='')
    phone = fields.Char(blank=True, default='')
    active = fields.Boolean(default=True)
    bic = fields.Char(
        'Bank Identifier Code', blank=True, default='', db_index=True,
        help='Sometimes called BIC or Swift.')

    class Meta:
        db_table = 'res_bank'
        ordering = ['name', 'id']
        verbose_name = 'Banco'
        verbose_name_plural = 'Bancos'

    @api.depends('bic')
    def _compute_display_name(self):
        """≙ ``_compute_display_name`` (``:35-39``)."""
        for bank in self:
            name = (bank.name or '') + (bank.bic and (' - ' + bank.bic) or '')
            bank.display_name = name

    @api.model
    def _search_display_name(self, operator, value):
        """≙ ``_search_display_name`` (``:41-48``): el BIC por prefijo y el
        nombre por contenido."""
        if operator in ('ilike', 'not ilike') and value:
            domain = ['|', ('bic', '=ilike', value + '%'),
                      ('name', 'ilike', value)]
            if operator == 'not ilike':
                domain = ['!', *domain]
            return domain
        # ``super()`` de la fuente: la implementación base vive como función
        # (``orm.models.search_display_name``), sin método en ``BaseModel``.
        return search_display_name(type(self), operator, value)

    @api.model_create_multi
    @classmethod
    def create(cls, vals_list):
        """≙ ``create`` (``:50-55``)."""
        for vals in vals_list:
            if vals.get('bic', False):
                vals['bic'] = vals['bic'].upper()
        return super().create(vals_list)

    def write(self, vals):
        """≙ ``write`` (``:57-60``)."""
        if vals.get('bic', False):
            vals['bic'] = vals['bic'].upper()
        return super().write(vals)

    @api.onchange('country')
    def _onchange_country_id(self):
        """≙ ``_onchange_country_id`` (``:62-65``)."""
        if self.country and self.country != self.state.country_id:
            self.state = False

    @api.onchange('state')
    def _onchange_state(self):
        """≙ ``_onchange_state`` (``:67-70``)."""
        if self.state.country_id:
            self.country = self.state.country_id


class ResPartnerBank(models.BaseModel, TimeStampedModel):
    """``res.partner.bank`` — ≙ ``odoo19c: res_bank.py:73-222``."""

    _name = 'res.partner.bank'
    _rec_name = 'acc_number'
    _description = 'Bank Accounts'
    _order = 'sequence, id'
    _check_company_domain = models.check_company_domain_parent_of

    @api.model
    def get_supported_account_types(self):
        """≙ ``get_supported_account_types`` (``:80-82``)."""
        return self._get_supported_account_types()

    @api.model
    def _get_supported_account_types(self):
        """≙ ``_get_supported_account_types`` (``:84-86``)."""
        return [('bank', _('Normal'))]

    active = fields.Boolean(default=True)
    acc_type = fields.Selection(
        selection=lambda x: x.env[
            'res.partner.bank'].get_supported_account_types(),
        compute='_compute_acc_type', string='Type',
        help='Bank account type: Normal or IBAN. Inferred from the bank '
             'account number.')
    acc_number = fields.Char(
        'Account Number', max_length=64, required=True,
        search='_search_acc_number')
    clearing_number = fields.Char(
        'Clearing Number', max_length=32, blank=True, default='')
    sanitized_acc_number = fields.Char(
        max_length=64, blank=True, default='', db_index=True,
        compute='_compute_sanitized_acc_number',
        string='Sanitized Account Number', readonly=True, store=True)
    acc_holder_name = fields.Char(
        max_length=255, blank=True,
        string='Account Holder Name',
        help='Account holder name, in case it is different than the name '
             'of the Account Holder',
        compute='_compute_account_holder_name', readonly=False, store=True)
    partner = fields.Many2one(
        'base.ResPartner', string='Account Holder', ondelete='cascade',
        null=False, related_name='bank_accounts',
        domain=['|', ('is_company', '=', True), ('parent_id', '=', False)])
    allow_out_payment = fields.Boolean(
        'Send Money',
        help='This account can be used for outgoing payments',
        default=False, copy=False, readonly=False)
    bank = fields.Many2one(
        'base.ResBank', string='Bank', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='accounts')
    bank_name = fields.Char(related='bank.name', readonly=False)
    bank_bic = fields.Char(related='bank.bic', readonly=False)
    sequence = fields.Integer(default=10)
    currency = fields.Many2one(
        'base.ResCurrency', string='Currency', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='bank_accounts')
    country_code = fields.Char(
        related='partner.country_code', string='Country Code')
    note = fields.Text('Notes', blank=True, default='')
    color = fields.Integer(compute='_compute_color')

    class Meta:
        db_table = 'res_partner_bank'
        ordering = ['sequence', 'id']
        constraints = [
            # ≙ ``_unique_number`` (``:106-109``): sobre el número saneado.
            models.UniqueConstraint(
                fields=['sanitized_acc_number', 'partner'],
                name='unique_partner_bank_account',
            ),
        ]

    @api.depends('acc_number')
    def _compute_sanitized_acc_number(self):
        """≙ ``_compute_sanitized_acc_number`` (``:111-114``)."""
        for bank in self:
            bank.sanitized_acc_number = sanitize_account_number(
                bank.acc_number)

    def _search_acc_number(self, operator, value):
        """≙ ``_search_acc_number`` (``:116-121``)."""
        if operator in ('in', 'not in'):
            value = [sanitize_account_number(i) for i in value]
        else:
            value = sanitize_account_number(value)
        return [('sanitized_acc_number', operator, value)]

    @api.depends('acc_number')
    def _compute_acc_type(self):
        """≙ ``_compute_acc_type`` (``:123-126``)."""
        for bank in self:
            bank.acc_type = self.retrieve_acc_type(bank.acc_number)

    @api.depends('partner')
    def _compute_account_holder_name(self):
        """≙ ``_compute_account_holder_name`` (``:128-131``)."""
        for bank in self:
            bank.acc_holder_name = bank.partner.name if bank.partner else ''

    @api.model
    def retrieve_acc_type(self, acc_number):
        """≙ ``retrieve_acc_type`` (``:133-137``): *"To be overridden by
        subclasses in order to support other account_types."*"""
        return 'bank'

    @api.depends('acc_number', 'bank')
    def _compute_display_name(self):
        """≙ ``_compute_display_name`` (``:139-142``)."""
        for acc in self:
            acc.display_name = (f'{acc.acc_number} - {acc.bank.name}'
                                if acc.bank else acc.acc_number)

    @api.depends('allow_out_payment')
    def _compute_color(self):
        """≙ ``_compute_color`` (``:144-147``)."""
        for bank in self:
            bank.color = 10 if bank.allow_out_payment else 1

    def _sanitize_vals(self, vals):
        """≙ ``_sanitize_vals`` (``:149-153``)."""
        if 'sanitized_acc_number' in vals:
            # no se escribe el saneado directamente
            vals['acc_number'] = vals.pop('sanitized_acc_number')
        if 'acc_number' in vals:
            vals['sanitized_acc_number'] = sanitize_account_number(
                vals['acc_number'])

    @api.model_create_multi
    @classmethod
    def create(cls, vals_list):
        """≙ ``create`` (``:155-159``)."""
        records = env()[cls._name]
        for vals in vals_list:
            records._sanitize_vals(vals)
        return super().create(vals_list)

    def write(self, vals):
        """≙ ``write`` (``:161-163``)."""
        self._sanitize_vals(vals)
        return super().write(vals)

    def action_archive_bank(self):
        """≙ ``action_archive_bank`` (``:165-172``): el archivado básico no
        vuelve a pintar la página, así que se pide una recarga."""
        self.ensure_one()
        self.action_archive()
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    def unlink(self):
        """≙ ``unlink`` (``:174-180``): una cuenta no se borra, se archiva,
        porque puede estar enlazada a asientos."""
        self.action_archive()
        return True

    def _user_can_trust(self):
        """≙ ``_user_can_trust`` (``:182-184``)."""
        self.ensure_one()
        return True

    def _find_or_create_bank_account(
            self, account_number, partner, company, *,
            allow_company_account_creation=False, extra_create_vals=None):
        """≙ ``_find_or_create_bank_account`` (``:186-222``).

        Busca la cuenta del contacto con ese número y la crea si no existe.
        No crea la de una empresa propia salvo
        ``allow_company_account_creation``.

        El filtro final por empresa (``:219-220``) espera a
        ``res-partner-company-id-0397``: sin ``company_id`` en la cuenta, se
        filtra sólo por ``active``.
        """
        bank_account = self.env['res.partner.bank'].sudo().with_context(
            active_test=False).search([
                ('acc_number', '=', account_number),
                ('partner', 'child_of', partner.commercial_partner_id.id),
            ])
        if not bank_account:
            company_partner_ids = self.env[
                'res.company']._get_company_partner_ids()
            if (not allow_company_account_creation
                    and partner.id in company_partner_ids):
                raise UserError(_(
                    'Please add your own bank account manually: '
                    '%(account_number)s (%(partner)s)',
                    account_number=account_number,
                    partner=partner.display_name,
                ))
            bank_account = self.env['res.partner.bank'].with_context(
                clean_context(self.env.context)).create({
                    **(extra_create_vals or {}),
                    'acc_number': account_number,
                    'partner': partner.id,
                    'allow_out_payment': False,
                })
        return bank_account.filtered_domain([
            ('active', '=', True),
        ]).sorted(lambda b: b.partner != partner).sudo(False)[:1]
