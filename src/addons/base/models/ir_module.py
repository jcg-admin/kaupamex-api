"""Catálogo técnico y solicitudes de ciclo de vida por base.

Adaptado de Odoo Community 19 ir.module.module (LGPL-3), revisión
abe4040ec1a45beee90fb694e4eae4453e46b389. Las solicitudes administrativas
programan estados transitorios; no sustituyen la ejecución del loader,
la preparación del esquema, los hooks ni la composición efectiva del registro.
"""
import base64
import functools
import logging
import os
import platform
import typing
from textwrap import dedent

import api
import fields
import lxml.html
import models
from django.apps import apps
from django.core.exceptions import ValidationError
from docutils import nodes
from docutils.core import publish_string
from docutils.transforms import Transform, writer_aux
from docutils.writers.html4css1 import Writer
from markupsafe import Markup

from addons.base.models.ir_http import get_current_request
from addons.base.models.timestamped_mixin import TimeStampedModel
from exceptions import AccessDenied, UserError
from modules.db import create_categories
from modules.module import Manifest, MissingDependency, adapt_version
from orm.models import invalidate_model
from tools import config
from tools.cache import ormcache
from tools.parse_version import parse_version
from tools.mail import html_sanitize
from tools.misc import file_open, get_flag
from tools.sql import SQL

T = typing.TypeVar('T')
_logger = logging.getLogger(__name__)

#: ≙ ``ACTION_DICT`` (``odoo19c: ir_module.py:35-40``): la acción que
#: devuelven los botones de instalación, actualización y desinstalación.
ACTION_DICT = {
    'view_mode': 'form',
    'res_model': 'base.module.upgrade',
    'target': 'new',
    'type': 'ir.actions.act_window',
}


def assert_log_admin_access(method: T, /) -> T:
    """Decorator checking that the calling user is an administrator, and
    logging the call.

    Raises an AccessDenied error if the user does not have administrator
    privileges, according to `user._is_admin()`.

    ≙ ``odoo19c: odoo/addons/base/models/ir_module.py:57-74``. El
    ``request.httprequest.remote_addr`` de la fuente es aquí el ``REMOTE_ADDR``
    de la petición Django en curso.
    """
    @functools.wraps(method)
    def check_and_log(self, *args, **kwargs):
        user = self.env.user
        request = get_current_request()
        origin = request.META.get('REMOTE_ADDR') if request else 'n/a'
        log_data = (method.__name__, self.sudo().mapped('display_name'),
                    user.login, user.id, origin)
        if not self.env.is_admin():
            _logger.warning(
                'DENY access to module.%s on %s to user %s ID #%s via %s',
                *log_data)
            raise AccessDenied()
        _logger.info(
            'ALLOW access to module.%s on %s to user %s #%s via %s',
            *log_data)
        return method(self, *args, **kwargs)
    return check_and_log


class IrModuleCategory(models.BaseModel, TimeStampedModel):
    """Aplicación: la categoría bajo la que se agrupan los addons.

    Adaptación de ``ir.module.category`` (``ir_module.py:76-91`` de la
    referencia), que vive en este mismo archivo allá. Es un árbol
    (``parent_id`` self-FK) y es lo que el instalador presenta como
    "Aplicaciones".

    Procedencia: ``name`` · ``description`` · ``sequence`` · ``visible``
    (default True) · ``exclusive`` · ``parent_id`` · ``child_ids``
    idénticos (``designs/ir-module-category-parent-id.md``);
    ``module_ids``/``privilege_ids`` → los ``related_name``
    correspondientes. ``xml_id`` **SÍ se porta** — ver :meth:`_compute_xml_id`.

    .. note:: Este párrafo decía que el campo *"no se porta: se computa desde
       ``ir.model.data``, el registro de datos declarativos XML de Odoo, que
       este árbol no tiene"*. La segunda mitad es falsa desde el porte de
       ``ir_model.py``: ``ir.model.data`` se declara en ``:2848`` con los
       cuatro campos que el cómputo necesita (``model``, ``res_id``,
       ``module``, ``name``). Ver :ref:`h-api-983`.
    """

    _name = 'ir.module.category'
    _description = "Application"
    _order = 'sequence, name, id'
    _allow_sudo_commands = False

    name = fields.Char()
    parent_id = fields.Many2one(
        'self', on_delete=models.PROTECT, null=True, blank=True,
        db_index=True, related_name='+', db_column='parent_id',
        help_text='Odoo parent_id. Null = aplicación de nivel 0.',
    )
    child_ids = fields.One2many(
        'ir.module.category', 'parent_id', string='Child Applications')
    description = fields.Text(blank=True, default='')
    sequence = fields.Integer(null=True, blank=True)
    visible = fields.Boolean(default=True)
    exclusive = fields.Boolean(default=False)

    #: ≙ ``xml_id`` (``odoo19c: ir_module.py:91``):
    #: ``fields.Char(string='External ID', compute='_compute_xml_id')``.
    #:
    #: **No persistido**, como allá: el dato vive en ``ir.model.data`` y una
    #: columna aquí sería una copia que esa tabla puede desmentir. Un
    #: ``compute`` sin ``store`` no lleva columna (TASK-API-0418).
    xml_id = fields.Char(
        string='External ID', compute='_compute_xml_id',
        help_text='Odoo xml_id. Identificador externo "modulo.nombre", '
                  'tomado de ir.model.data.',
    )

    class Meta:
        db_table = 'ir_module_category'
        ordering = ['sequence', 'name', 'id']   # derivado de _order
        verbose_name = 'Aplicación'
        verbose_name_plural = 'Aplicaciones'

    def _compute_xml_id(self):
        """≙ ``_compute_xml_id`` (``odoo19c: ir_module.py:93-99``).

        El identificador externo de una categoria es ``"<modulo>.<nombre>"``,
        y sale de ``ir.model.data`` — no de esta tabla.

        Dos fidelidades que conviene senalar porque no se leen solas:

        - **la cadena vacia cuando nadie lo declaro**, no ``None``: es el
          ``xml_ids.get(cat.id, [''])[0]`` de ``:99``, y es lo que deja al
          consumidor sin ramificar;
        - **el primero cuando hay varios**. Un mismo registro puede llevar
          identificador de mas de un modulo —lo dice el propio
          ``_process_end_unlink_record`` de la fuente— y el campo es ``Char``,
          asi que entrega uno.

        La fuente busca por ``('model', '=', self._name)``; aqui igual, con la
        identidad contractual de :func:`orm.registry.identity_of` —el
        ``_name`` cuando la clase lo declara—, que es la que escribe
        ``IrModelData._update_xmlids``.
        """
        fila = (apps.get_model('base', 'IrModelData').objects
                .filter(model=self._name, res_id=self.pk)
                .values_list('module', 'name').first())
        self.xml_id = value = f'{fila[0]}.{fila[1]}' if fila else ''
        return value

    def _check_parent_not_circular(self):
        """≙ ``_check_parent_not_circular`` (``ir_module.py:102-105``).

        Mensaje de la fuente, verbatim: *"You cannot create recursive
        categories."* Las categorias anidan —una aplicacion tiene
        sub-aplicaciones—, asi que la guarda distingue profundidad de ciclo
        recorriendo hacia arriba, no prohibiendo el padre.

        Con un ciclo persistido, cualquier recorrido del arbol de categorias
        —el que el instalador presenta agrupado— no termina.
        """
        seen = set()
        current = self.parent_id
        while current:
            if current.pk == self.pk or current.pk in seen:
                raise ValidationError(
                    'No se pueden crear categorías recursivas.')
            seen.add(current.pk)
            current = current.parent_id

    def save(self, *args, **kwargs):
        """``@api.constrains('parent_id')`` de la fuente."""
        self._check_parent_not_circular()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class MyFilterMessages(Transform):
    """
    Custom docutils transform to remove `system message` for a document and
    generate warnings.

    (The standard filter removes them based on some `report_level` passed in
    the `settings_override` dictionary, but if we use it, we can't see them
    and generate warnings.)

    ≙ ``odoo19c: odoo/addons/base/models/ir_module.py:107-128``.
    """
    default_priority = 870

    def apply(self):
        # Use `findall()` if available (docutils >= 0.20), otherwise fallback
        # to `traverse()`. This ensures compatibility across environments
        # with different docutils versions.
        if hasattr(self.document, 'findall'):
            nodes_iter = self.document.findall(nodes.system_message)
        else:
            nodes_iter = self.document.traverse(nodes.system_message)

        for node in nodes_iter:
            _logger.debug("docutils' system message present: %s", str(node))
            node.parent.remove(node)


class MyWriter(Writer):
    """
    Custom docutils html4ccs1 writer that doesn't add the warnings to the
    output document.

    ≙ ``odoo19c: odoo/addons/base/models/ir_module.py:131-137``.
    """
    def get_transforms(self):
        return [MyFilterMessages, writer_aux.Admonitions]


class IrModule(models.BaseModel, TimeStampedModel):
    """Un addon del árbol, con la metadata que declara su ``__manifest__.py``.

    ``name`` es el **nombre técnico** —la carpeta—, igual que en la referencia.
    Es lo que lo distingue del catálogo comercial, cuyo ``code`` es un nombre
    de dominio que puede no coincidir con ninguna carpeta.

    Ningún ``Char`` de aquí lleva tope (H-API-750)
    ==============================================

    Los **16** ``fields.Char`` de
    ``odoo19c: odoo/addons/base/models/ir_module.py`` se declaran sin tamaño,
    así que la columna es un ``varchar`` sin límite. Los nuestros llevaban
    topes inventados —``summary`` 255, ``shortdesc`` 200, ``name`` 100,
    ``version`` 32— y el primero ya había truncado datos reales.

    El tope no se subió: se **retiró**, porque este stack expresa exactamente
    lo que la referencia tiene. Medido en el entorno, no de memoria::

        supports_unlimited_charfield = True   # PostgreSQL de Django 6
        CharField(max_length=None).db_type()  -> 'varchar'
        CharField(max_length=255).db_type()   -> 'varchar(255)'

    Que el tope era arbitrario lo dice la propia referencia: su ``summary`` más
    largo mide **251** caracteres (``account_add_gln``, de 328 manifiestos con
    ``summary``) — cuatro por debajo del techo que teníamos. Un límite que la
    fuente no impone y que su propio corpus casi toca no protege de nada; sólo
    espera para romper.

    La ruta fuente de categoría también se conserva sin un tope arbitrario.

    Cobertura de campos — 28 de 31, medida
    ======================================

    ``odoo19c: odoo/addons/base/models/ir_module.py:158-330`` declara **31**
    campos; el puerto declara **25** con el mismo nombre (medido por AST sobre
    las dos clases). ``version`` y ``category_path`` son forma nuestra:
    conservan metadata del manifiesto. ``latest_version`` guarda la versión
    realmente instalada y ``installed_version`` se calcula desde el manifiesto,
    con los nombres «incorrectos» que la fuente declara a propósito; el valor
    histórico desconocido permanece NULL: no se infiere del catálogo.

    Faltan **3**: los tres ``*_by_module`` (introspección de menús, vistas
    e informes). Su porte cuelga de TASK-API-0397. ``icon_image`` e
    ``icon_flag`` se portaron con ``_get_icon_image``
    (``designs/ir-module-icon-image.md``), y ``description_html`` con
    ``_get_desc`` (``designs/ir-module-description-html.md``).

    .. note:: Este párrafo decía «9 de 31» y «``exclusion_ids`` sin portar».
       Las dos cosas quedaron atrás: el modelo de exclusiones se portó, y
       ``dependencies_id`` y ``exclusion_ids`` se declaran con la forma de la
       fuente (``designs/ir-module-dependency-module-id.md``).
    """

    _name = 'ir.module.module'
    _rec_name = "shortdesc"
    _rec_names_search = ['name', 'shortdesc', 'summary']
    _description = "Module"
    _order = 'application desc,sequence,name'
    _allow_sudo_commands = False

    # Estado persistido por base: las transiciones programan el trabajo del
    # loader.
    STATE_UNINSTALLABLE = 'uninstallable'
    STATE_UNINSTALLED = 'uninstalled'
    STATE_INSTALLED = 'installed'
    STATE_TO_INSTALL = 'to install'
    STATE_TO_UPGRADE = 'to upgrade'
    STATE_TO_REMOVE = 'to remove'
    STATES = [
        (STATE_UNINSTALLABLE, 'No instalable'),
        (STATE_UNINSTALLED, 'No instalado'),
        (STATE_INSTALLED, 'Instalado'),
        (STATE_TO_INSTALL, 'Pendiente de instalación'),
        (STATE_TO_UPGRADE, 'Pendiente de actualización'),
        (STATE_TO_REMOVE, 'Pendiente de desinstalación'),
    ]

    # Las diez licencias del titular, verbatim de la referencia. NO se recorta
    # la lista a las que hoy usamos: recortarla obligaría a re-etiquetar una
    # fuente el día que aparezca, que es lo que DEC-KX-03 prohíbe.
    LICENSES = [
        ('GPL-2', 'GPL Version 2'),
        ('GPL-2 or any later version', 'GPL-2 o posterior'),
        ('GPL-3', 'GPL Version 3'),
        ('GPL-3 or any later version', 'GPL-3 o posterior'),
        ('AGPL-3', 'Affero GPL-3'),
        ('LGPL-3', 'LGPL Version 3'),
        ('Other OSI approved licence', 'Otra licencia aprobada por OSI'),
        ('OEEL-1', 'Odoo Enterprise Edition License v1.0'),
        ('OPL-1', 'Odoo Proprietary License v1.0'),
        ('Other proprietary', 'Otra propietaria'),
        # Añadida: un addon escrito por nosotros, sin código copiado de una
        # fuente externa. No está en la referencia porque allá todo addon
        # declara una de las suyas.
        ('Confidential', 'Propietaria de Kaupamex'),
    ]

    name = fields.Char(
        unique=True, db_index=True,
        help_text=('Nombre técnico = carpeta del addon (Odoo '
                   'ir.module.module.name).'),
    )
    shortdesc = fields.Char(
        blank=True, default='',
        help_text=('Nombre legible del manifest (Odoo shortdesc ← manifest '
                   'name).'),
    )
    summary = fields.Char(blank=True, default='')
    description = fields.Text(
        blank=True, default='',
        help_text='Descripción larga del manifest (Odoo description).',
    )
    author = fields.Char(
        blank=True, default='',
        help_text='Odoo author. NO cae a "Unknown": modules.module ya rellena '
                  'el autor del proyecto cuando el manifest calla, así que '
                  'ese literal guardaría un dato falso para un addon propio.',
    )
    maintainer = fields.Char(blank=True, null=True, default='')
    contributors = fields.Text(
        blank=True, null=True, default='',
        help_text='Odoo contributors. La fuente la declara Text porque la '
                  'lista se aplana a una cadena separada por comas.',
    )
    website = fields.Char(blank=True, default='')
    url = fields.Char(
        blank=True, default='',
        help_text='Odoo url, con respaldo a live_test_url del manifest.',
    )
    icon = fields.Char(
        blank=True, null=True, default='',
        help_text='Odoo icon: la RUTA del icono, no el binario. El binario es '
                  'icon_image, computado.',
    )
    description_html = fields.Html(
        string='Description HTML', compute='_get_desc')
    icon_image = fields.Binary(string='Icon', compute='_get_icon_image')
    icon_flag = fields.Char(string='Flag', compute='_get_icon_image')
    to_buy = fields.Boolean(
        default=False,
        help_text='Odoo to_buy. Siempre False aquí: marca un módulo del '
                  'catálogo comercial de la fuente, que este árbol no '
                  'consulta.',
    )
    has_iap = fields.Boolean(compute='_compute_has_iap')
    dependencies_id = fields.One2many(
        'ir.module.module.dependency', 'module_id', string='Dependencies',
        readonly=True)
    exclusion_ids = fields.One2many(
        'ir.module.module.exclusion', 'module_id', string='Exclusions',
        readonly=True)
    country_ids = fields.Many2many(
        'res.country', 'module_country', 'module_id', 'country_id',
        blank=True, related_name='+')
    demo = fields.Boolean(
        default=False,
        help_text='Odoo demo: el addon tiene datos de demostración cargados.',
    )
    category_id = fields.Many2one(
        IrModuleCategory, on_delete=models.PROTECT, null=True, blank=True,
        related_name='modules', db_column='category_id',
        help_text='Odoo category_id: hoja del árbol técnico de categorías.',
    )
    category_path = fields.Char(
        blank=True, default='Uncategorized', editable=False,
        help_text=('Ruta original del manifiesto; preserva historia y '
                   'contrato HTTP.'),
    )
    version = fields.Char(blank=True, default='1.0')
    # attention: Incorrect field names !!
    #   installed_version refers the latest version (the one on disk)
    #   latest_version refers the installed version (the one in database)
    #   published_version refers the version available on the repository
    installed_version = fields.Char('Latest Version',
                                    compute='_get_latest_version')
    latest_version = fields.Char(
        'Installed Version', blank=True, null=True, default=None,
        editable=False,
        help_text=('Versión realmente instalada; NULL si no existe evidencia '
                   'de instalación.'),
    )
    published_version = fields.Char(
        'Published Version', blank=True, null=True, editable=False)
    # Lo nombra ``_order``; sin él el atributo describiría un orden que este
    # modelo no puede cumplir. ``odoo19c: …/ir_module.py:294`` — default 100.
    sequence = fields.Integer(default=100)
    license = fields.Selection(
        max_length=32, choices=LICENSES, default='LGPL-3',
        help_text=('Licencia declarada por el manifest. NO se re-etiqueta '
                   '(DEC-KX-03).'),
    )
    application = fields.Boolean(
        default=False,
        help_text=('Addon vendible como aplicación, no técnico (Odoo '
                   'application).'),
    )
    auto_install = fields.Boolean(default=False)
    state = fields.Selection(
        max_length=16, choices=STATES, default=STATE_UNINSTALLED,
        db_index=True,
        help_text='Estado de instalación persistido en la base del módulo.',
    )

    class Meta:
        db_table = 'ir_module_module'
        # Derivado de _order. ``application desc`` es ``-application``: las
        # aplicaciones vendibles primero, luego la secuencia, luego el nombre.
        ordering = ['-application', 'sequence', 'name']
        verbose_name = 'Módulo técnico'

    def __str__(self):
        """Consume ``_rec_name``, con respaldo al nombre técnico.

        La referencia etiqueta el registro por ``shortdesc`` (el nombre legible
        del manifest). Aquí ese campo admite vacío —hay filas sembradas desde
        carpetas sin manifest—, así que se cae al ``name`` técnico en vez de
        devolver una cadena vacía.
        """
        return getattr(self, self._rec_name, '') or self.name

    def check_external_dependencies(self, module_name, newstate='to install'):
        """≙ ``check_external_dependencies``
        (``odoo19c: ir_module.py:351-376``)."""
        manifest = Manifest.for_addon(module_name)
        if not manifest:
            # unavailable module, there is no point in checking dependencies
            return
        try:
            manifest.check_manifest_dependencies()
        except MissingDependency as e:
            if newstate == 'to install':
                msg = self.env._(
                    'Unable to install module "%(module)s" because an '
                    'external dependency is not met: %(dependency)s',
                    module=module_name, dependency=e.dependency)
            elif newstate == 'to upgrade':
                msg = self.env._(
                    'Unable to upgrade module "%(module)s" because an '
                    'external dependency is not met: %(dependency)s',
                    module=module_name, dependency=e.dependency)
            else:
                msg = self.env._(
                    'Unable to process module "%(module)s" because an '
                    'external dependency is not met: %(dependency)s',
                    module=module_name, dependency=e.dependency)

            install_package = None
            if platform.system() == 'Linux':
                distro = platform.freedesktop_os_release()
                id_likes = {distro['ID'], *distro.get('ID_LIKE', '').split()}
                if 'debian' in id_likes or 'ubuntu' in id_likes:
                    apt = manifest['external_dependencies'].get('apt', {})
                    if package := apt.get(e.dependency):
                        install_package = f'apt install {package}'

            if install_package:
                msg += self.env._(
                    "\nIt can be installed running: %s", install_package)

            raise UserError(msg) from e

    def _state_update(self, newstate, states_to_update, level=100):
        """≙ ``_state_update`` (``odoo19c: ir_module.py:378-405``)."""
        if level < 1:
            raise UserError(
                self.env._('Recursion error in modules dependencies!'))

        for module in self:
            if module.state not in states_to_update:
                continue

            # determine dependency modules to update/others
            update_mods, ready_mods = self.browse(), self.browse()
            for dep in module.dependencies_id:
                if dep.state == 'unknown':
                    raise UserError(self.env._(
                        'You try to install module "%(module)s" that depends '
                        'on module "%(dependency)s".\nBut the latter module '
                        'is not available in your system.',
                        module=module.name, dependency=dep.name,
                    ))
                if dep.depend_id.state == newstate:
                    ready_mods += dep.depend_id
                else:
                    update_mods += dep.depend_id

            # update dependency modules that require it
            update_mods._state_update(
                newstate, states_to_update, level=level - 1)

            if module.state in states_to_update:
                # check dependencies and update module itself
                self.check_external_dependencies(module.name, newstate)
                module.write({'state': newstate})

    @assert_log_admin_access
    def button_install(self):
        """≙ ``button_install`` (``odoo19c: ir_module.py:407-474``).

        **Divergencia de mecanismo, declarada:** ``res.company`` es aquí un
        modelo de Django y no un ``BaseModel``, así que
        ``self.env['res.company'].search([]).country_id`` (``:409``) recorre
        las compañías de la base del entorno (``env.db_alias``) y lee su
        ``country_id`` por el campo —calculado desde la dirección del
        partner, como allá—; el resultado se entrega como recordset de
        ``res.country``, que sí es ``BaseModel``. A diferencia del
        ``search`` de la fuente, el recorrido no aplica las reglas de
        compañía: el botón exige administrador.
        """
        companies = apps.get_model('base', 'ResCompany').objects.using(
            self.env.db_alias)
        company_countries = self.env['res.country'].browse(
            {company.country_id.id for company in companies
             if company.country_id})
        # domain to select auto-installable (but not yet installed) modules
        auto_domain = [('state', '=', 'uninstalled'),
                       ('auto_install', '=', True)]

        # determine whether an auto-install module must be installed:
        #  - all its dependencies are installed or to be installed,
        #  - at least one dependency is 'to install'
        #  - if the module is country specific, at least one company is in
        #    one of the countries
        install_states = frozenset(('installed', 'to install', 'to upgrade'))

        def must_install(module):
            states = {dep.state for dep in module.dependencies_id
                      if dep.auto_install_required}
            return states <= install_states and 'to install' in states and (
                not module.country_ids
                or module.country_ids & company_countries
            )

        modules = self
        while modules:
            # Mark the given modules and their dependencies to be installed.
            modules._state_update('to install', ['uninstalled'])

            # Determine which auto-installable modules must be installed.

            if config.skip_auto_install():
                modules = None
            else:
                modules = self.search(auto_domain).filtered(must_install)

        # the modules that are installed/to install/to upgrade
        install_mods = self.search([('state', 'in', list(install_states))])

        # check individual exclusions
        install_names = {module.name for module in install_mods}
        for module in install_mods:
            for exclusion in module.exclusion_ids:
                if exclusion.name in install_names:
                    raise UserError(self.env._(
                        'Modules "%(module)s" and "%(incompatible_module)s" '
                        'are incompatible.',
                        module=module.shortdesc,
                        incompatible_module=exclusion.exclusion_id.shortdesc,
                    ))

        # check category exclusions
        def closure(module):
            todo = result = module
            while todo:
                result |= todo
                todo = todo.dependencies_id.depend_id
            return result

        exclusives = self.env['ir.module.category'].search(
            [('exclusive', '=', True)])
        for category in exclusives:
            # retrieve installed modules in category and sub-categories
            categories = category.search([('id', 'child_of', category.ids)])
            modules = install_mods.filtered(
                lambda mod: mod.category_id in categories)
            # the installation is valid if all installed modules in categories
            # belong to the transitive dependencies of one of them
            if modules and not any(
                    modules <= closure(module) for module in modules):
                labels = dict(
                    self.fields_get(['state'])['state']['selection'])
                raise UserError(
                    self.env._(
                        'You are trying to install incompatible modules in '
                        'category "%(category)s":%(module_list)s',
                        category=category.name, module_list=''.join(
                            f"\n- {module.shortdesc} "
                            f"({labels[module.state]})"
                            for module in modules
                        ))
                )

        return dict(ACTION_DICT, name=self.env._('Install'))

    @assert_log_admin_access
    def button_uninstall(self):
        """≙ ``button_uninstall`` (``odoo19c: ir_module.py:668-681``)."""
        un_installable_modules = (set(config.server_wide_modules())
                                  & set(self.mapped('name')))
        if un_installable_modules:
            raise UserError(self.env._(
                "Those modules cannot be uninstalled: %s",
                ', '.join(un_installable_modules)))
        if any(state not in ('installed', 'to upgrade')
               for state in self.mapped('state')):
            raise UserError(self.env._(
                "One or more of the selected modules have already been "
                "uninstalled, if you believe this to be an error, you may "
                "try again later or contact support."
            ))
        deps = self.downstream_dependencies()
        (self + deps).write({'state': 'to remove'})
        return dict(ACTION_DICT, name=self.env._('Uninstall'))

    @assert_log_admin_access
    def button_uninstall_wizard(self):
        """ Launch the wizard to uninstall the given module. """
        # ≙ ``button_uninstall_wizard`` (``odoo19c: ir_module.py:683-694``).
        # El asistente ``base.module.uninstall`` no está portado: la acción
        # es la de la fuente, y abrirla exige esa otra unidad.
        return {
            'type': 'ir.actions.act_window',
            'target': 'new',
            'name': self.env._('Uninstall module'),
            'view_mode': 'form',
            'res_model': 'base.module.uninstall',
            'context': {'default_module_ids': self.ids},
        }

    @assert_log_admin_access
    def button_upgrade(self):
        """≙ ``button_upgrade`` (``odoo19c: ir_module.py:703-751``)."""
        if not self:
            return
        Dependency = self.env['ir.module.module.dependency']
        self.update_list()

        todo = list(self)
        if 'base' in self.mapped('name'):
            # If an installed module is only present in the dependency graph
            # through a new, uninstalled dependency, it will not have been
            # selected yet. An update of 'base' should also update these
            # modules, and as a consequence, install the new dependency.
            todo.extend(self.search([
                ('state', '=', 'installed'),
                ('name', '!=', 'studio_customization'),
                ('id', 'not in', self.ids),
            ]))
        i = 0
        while i < len(todo):
            module = todo[i]
            i += 1
            if module.state not in ('installed', 'to upgrade'):
                raise UserError(self.env._(
                    "Cannot upgrade module “%s”. It is not installed.",
                    module.name))
            if self.get_module_info(module.name).get("installable", True):
                self.check_external_dependencies(module.name, 'to upgrade')
            for dep in Dependency.search([('name', '=', module.name)]):
                if (
                    dep.module_id.state == 'installed'
                    and dep.module_id not in todo
                    and dep.module_id.name != 'studio_customization'
                ):
                    todo.append(dep.module_id)

        self.browse(module.id for module in todo).write(
            {'state': 'to upgrade'})

        to_install = []
        for module in todo:
            if not self.get_module_info(module.name).get("installable", True):
                continue
            for dep in module.dependencies_id:
                if dep.state == 'unknown':
                    raise UserError(self.env._(
                        'You try to upgrade the module %(module)s that '
                        'depends on the module: %(dependency)s.\nBut this '
                        'module is not available in your system.',
                        module=module.name, dependency=dep.name))
                if dep.state == 'uninstalled':
                    to_install += self.search([('name', '=', dep.name)]).ids

        self.browse(to_install).button_install()
        return dict(ACTION_DICT, name=self.env._('Apply Schedule Upgrade'))

    @classmethod
    def get_module_info(cls, name):
        """≙ ``get_module_info`` (``odoo19c: ir_module.py:165-173``),
        verbatim (``designs/ir-module-icon-image.md``)."""
        if isinstance(name, str):
            # we have no info for studio_customization
            # imported modules are not found using this method
            return Manifest.for_addon(name, display_warning=False) or {}
        if isinstance(name, Manifest):
            return name
        return {}

    @api.depends('name', 'description')
    def _get_desc(self):
        """≙ ``_get_desc`` (``odoo19c: ir_module.py:175-209``)."""
        def _apply_description_images(doc):
            html = lxml.html.document_fromstring(doc)
            for element, _attribute, _link, _pos in html.iterlinks():
                if (element.get('src') and '//' not in element.get('src')
                        and 'static/' not in element.get('src')):
                    element.set('src', "/%s/static/description/%s" % (
                        module.name, element.get('src')))
            return html_sanitize(
                lxml.html.tostring(html, encoding='unicode'))

        for module in self:
            if not module.name:
                module.description_html = False
                continue
            path = os.path.join(module.name, 'static/description/index.html')
            try:
                with file_open(path, 'rb') as desc_file:
                    doc = desc_file.read().decode()
                    module.description_html = _apply_description_images(doc)
            except FileNotFoundError:
                overrides = {
                    'embed_stylesheet': False,
                    'doctitle_xform': False,
                    'output_encoding': 'unicode',
                    'xml_declaration': False,
                    'file_insertion_enabled': False,
                }
                raw_description = module.description or ''

                try:
                    output = publish_string(
                        source=raw_description, settings_overrides=overrides,
                        writer=MyWriter())
                except Exception as e:
                    _logger.warning(
                        "Failed to render module description for %s: %s. "
                        "Falling back to raw description.", module.name, e)
                    output = (Markup('<pre><code>%s</code></pre>')
                              % raw_description)

                module.description_html = _apply_description_images(output)

    @api.depends('icon')
    def _get_icon_image(self):
        """≙ ``_get_icon_image`` (``odoo19c: ir_module.py:249-272``)."""
        self.icon_image = ''
        self.icon_flag = ''
        for module in self:
            if not module.id:
                continue
            manifest = self.get_module_info(module.name)
            if module.icon:
                path = module.icon or ''
            elif manifest:
                path = manifest.get('icon', '')
            else:
                path = Manifest.for_addon('base').icon
            path = path.removeprefix("/")
            if path:
                try:
                    with file_open(path, 'rb', filter_ext=(
                            '.png', '.svg', '.gif', '.jpeg', '.jpg',
                    )) as image_file:
                        module.icon_image = base64.b64encode(
                            image_file.read())
                except OSError:
                    module.icon_image = ''
            countries = manifest.get('countries', [])
            country_code = len(countries) == 1 and countries[0]
            module.icon_flag = (
                get_flag(country_code.upper()) if country_code else '')

    @api.depends('name')
    def _get_latest_version(self):
        """≙ ``_get_latest_version`` (``odoo19c: ir_module.py:211-215``).

        Asigna ``installed_version``, la versión que el manifest declara en
        disco; lo instalado vive en ``latest_version``.
        """
        default_version = adapt_version('1.0')
        for module in self:
            module.installed_version = self.get_module_info(module.name).get(
                'version', default_version)

    @classmethod
    def _get_id(cls, name):
        """≙ ``_get_id`` (``odoo19c: ir_module.py:906-909``).

        La fuente lo resuelve con SQL crudo para saltarse la caché del ORM.
        Aquí basta ``values_list``: la razón de aquel SQL es el ``flush_model``
        previo, que es un mecanismo de su ORM y no del nuestro.
        """
        return cls.objects.filter(name=name).values_list(
            'pk', flat=True).first()

    @classmethod
    def _get(cls, name):
        """≙ ``_get`` (``odoo19c: ir_module.py:898-903``).

        Devuelve ``None`` cuando el módulo no existe, que es lo que aquí
        significa el *recordset vacío* de la fuente.

        El ``.sudo()`` de la fuente **no se porta**: aquí la autorización
        efectiva es por capacidad (DEC-11, ``HasCapability``, fail-closed), no
        un escalado de privilegio colgado del propio registro.
        """
        if not name:
            return None
        return cls.objects.filter(name=name).first()

    def _compute_has_iap(self):
        """≙ ``_compute_has_iap`` (``odoo19c: ir_module.py:333-335``)."""
        for module in self:
            module.has_iap = bool(module.id) and 'iap' in (
                module.upstream_dependencies(exclude_states=('',))
                .mapped('name'))

    @api.ondelete(at_uninstall=False)
    def _unlink_except_installed(self):
        """≙ ``_unlink_except_installed`` (``ir_module.py:337-341``)."""
        for module in self:
            if module.state in ('installed', 'to upgrade', 'to remove',
                                'to install'):
                raise UserError(self.env._(
                    'You are trying to remove a module that is installed or '
                    'will be installed.'))

    def unlink(self):
        """≙ ``unlink`` (``odoo19c: ir_module.py:343-345``)."""
        self.env.registry.clear_cache('stable')
        return super().unlink()

    @staticmethod
    def get_values_from_terp(terp):
        """≙ ``get_values_from_terp`` (``odoo19c: ir_module.py:752-768``),
        verbatim."""
        return {
            'description': dedent(terp.get('description', '')),
            'shortdesc': terp.get('name', ''),
            'author': terp.get('author', 'Unknown'),
            'maintainer': terp.get('maintainer', False),
            'contributors': ', '.join(terp.get('contributors', [])) or False,
            'website': terp.get('website', ''),
            'license': terp.get('license', 'LGPL-3'),
            'sequence': terp.get('sequence', 100),
            'application': terp.get('application', False),
            'auto_install': terp.get('auto_install', False) is not False,
            'icon': terp.get('icon', False),
            'summary': terp.get('summary', ''),
            'url': terp.get('url') or terp.get('live_test_url', ''),
            'to_buy': False
        }

    @api.model_create_multi
    @classmethod
    def create(cls, vals_list):
        """≙ ``create`` (``odoo19c: ir_module.py:771-783``).

        El cuerpo es el de la fuente. Es ``classmethod`` porque el ``create``
        de ``BaseModel`` lo es en este árbol (``orm/models.py:866-868``);
        ``self.env`` se lee del recordset devuelto, que lleva su entorno.
        """
        modules = super().create(vals_list)
        module_metadata_list = [{
            'name': 'module_%s' % module.name,
            'model': 'ir.module.module',
            'module': 'base',
            'res_id': module.id,
            'noupdate': True,
        } for module in modules]
        modules.env['ir.model.data'].create(module_metadata_list)
        return modules

    @assert_log_admin_access
    @api.model
    def update_list(self):
        """≙ ``update_list`` (``odoo19c: ir_module.py:785-821``).

        Devuelve ``[actualizados, añadidos]``. El recorrido de
        ``modules.Manifest.all_addon_manifests()`` es el de la fuente sobre
        ``ADDONS_PATHS``, el sustituto de ``odoo.addons.__path__``.
        """
        res = [0, 0]    # [update, add]

        default_version = adapt_version('1.0')
        known_mods = self.with_context(lang=None).search([])
        known_mods_names = {mod.name: mod for mod in known_mods}

        # iterate through detected modules and update/create them in db
        for manifest in Manifest.all_addon_manifests():
            mod = known_mods_names.get(manifest.name)
            terp = self.get_module_info(manifest)
            values = self.get_values_from_terp(terp)

            if mod:
                updated_values = {}
                for key in values:
                    old = getattr(mod, key)
                    if (old or values[key]) and values[key] != old:
                        updated_values[key] = values[key]
                if (terp.get('installable', True)
                        and mod.state == 'uninstallable'):
                    updated_values['state'] = 'uninstalled'
                if parse_version(terp.get('version', default_version)) > \
                        parse_version(mod.latest_version or default_version):
                    res[0] += 1
                if updated_values:
                    mod.write(updated_values)
            elif not manifest or not terp:
                continue
            else:
                state = ("uninstalled" if terp.get('installable', True)
                         else "uninstallable")
                mod = self.create(
                    dict(name=manifest.name, state=state, **values))
                res[1] += 1

            mod._update_from_terp(terp)

        return res

    def _update_from_terp(self, terp):
        """≙ ``_update_from_terp`` (``odoo19c: ir_module.py:823-827``)."""
        self._update_dependencies(
            terp.get('depends', []), terp.get('auto_install'))
        self._update_countries(terp.get('countries', []))
        self._update_exclusions(terp.get('excludes', []))
        self._update_category(terp.get('category', 'Uncategorized'))

    def _update_dependencies(self, depends=None, auto_install_requirements=()):
        """≙ ``_update_dependencies`` (``odoo19c: ir_module.py:829-840``).

        Cada ``cr.execute`` de la fuente pasa por ``env.execute_query``: aquí
        ``env.cr`` es la conexión de Django, sin ``execute``. El ``INSERT``
        añade ``create_date``/``write_date``: en la fuente esas columnas
        admiten nulo y aquí son NOT NULL sin default en la base. Es la misma
        forma que ``IrModelData._build_insert_xmlids_values``
        (``ir_model.py``) ya usa para su ``INSERT`` crudo. Por la misma
        razón nombra ``auto_install_required`` con el ``default=True`` del
        campo (``odoo19c: ir_module.py:1016-1017``); el ``UPDATE`` siguiente
        la fija como en la fuente.
        """
        self.env['ir.module.module.dependency'].flush_model()
        existing = {dep.name for dep in self.dependencies_id}
        needed = set(depends or [])
        for dep in (needed - existing):
            self.env.execute_query(SQL(
                'INSERT INTO ir_module_module_dependency '
                '(module_id, name, auto_install_required, '
                'create_date, write_date) '
                "values (%s, %s, TRUE, now() at time zone 'UTC', "
                "now() at time zone 'UTC')", self.id, dep))
        for dep in (existing - needed):
            self.env.execute_query(SQL(
                'DELETE FROM ir_module_module_dependency '
                'WHERE module_id = %s and name = %s', self.id, dep))
        self.env.execute_query(SQL(
            'UPDATE ir_module_module_dependency '
            'SET auto_install_required = (name = any(%s)) '
            'WHERE module_id = %s',
            list(auto_install_requirements or ()), self.id))
        self.env['ir.module.module.dependency'].invalidate_model(
            ['auto_install_required'])
        self.invalidate_recordset(['dependencies_id'])

    def _update_countries(self, countries=()):
        """≙ ``_update_countries`` (``odoo19c: ir_module.py:842-850``).

        Cada ``cr.execute`` pasa por ``env.execute_query``, como en
        :meth:`_update_dependencies`. ``module_country`` es la tabla de un
        Many2many: sin par de auditoría. ``res.company`` es un modelo de
        Django, y su recordset vacío es la clase: ``invalidate_model`` se
        llama con ella, como ``flush_model(AccountAccount, …)`` en
        ``addons/account/models/digest.py:139``.
        """
        existing = set(self.country_ids.ids)
        needed = set(self.env['res.country'].search(
            [('code', 'in', [c.upper() for c in countries])]).ids)
        for dep in (needed - existing):
            self.env.execute_query(SQL(
                'INSERT INTO module_country (module_id, country_id) '
                'values (%s, %s)', self.id, dep))
        for dep in (existing - needed):
            self.env.execute_query(SQL(
                'DELETE FROM module_country '
                'WHERE module_id = %s and country_id = %s', self.id, dep))
        self.invalidate_recordset(['country_ids'])
        invalidate_model(self.env['res.company'],
                         ['uninstalled_l10n_module_ids'])

    def _update_exclusions(self, excludes=None):
        """≙ ``_update_exclusions`` (``odoo19c: ir_module.py:852-860``).

        El ``INSERT`` lleva el par de auditoría por la misma razón que el de
        :meth:`_update_dependencies`.
        """
        self.env['ir.module.module.exclusion'].flush_model()
        existing = {excl.name for excl in self.exclusion_ids}
        needed = set(excludes or [])
        for name in (needed - existing):
            self.env.execute_query(SQL(
                'INSERT INTO ir_module_module_exclusion '
                '(module_id, name, create_date, write_date) '
                "VALUES (%s, %s, now() at time zone 'UTC', "
                "now() at time zone 'UTC')", self.id, name))
        for name in (existing - needed):
            self.env.execute_query(SQL(
                'DELETE FROM ir_module_module_exclusion '
                'WHERE module_id=%s AND name=%s', self.id, name))
        self.invalidate_recordset(['exclusion_ids'])

    def _check(self):
        """≙ ``_check`` (``odoo19c: ir_module.py:894-897``).

        La fuente lo llama desde ``load_module_graph``
        (``odoo19c: odoo/modules/loading.py:212``); el cargador del puerto
        corre por migraciones de Django y no tiene ese punto, así que aquí
        no tiene llamador todavía.
        """
        for module in self:
            if not module.description_html:
                _logger.warning('module %s: description is empty!',
                                module.name)

    def _update_category(self, category='Uncategorized'):
        """≙ ``_update_category`` (``odoo19c: ir_module.py:862-877``).

        ``create_categories`` del puerto espera un cursor de Django
        (``modules/db.py``); ``env.cr`` es aquí la conexión, así que se le pasa
        un cursor suyo.
        """
        current_category = self.category_id
        seen = set()
        current_category_path = []
        while current_category:
            current_category_path.insert(0, current_category.name)
            seen.add(current_category.id)
            if current_category.parent_id.id in seen:
                current_category.parent_id = False
                _logger.warning(
                    'category %r ancestry loop has been detected and fixed',
                    current_category)
            current_category = current_category.parent_id

        categs = category.split('/')
        if categs != current_category_path:
            with self.env.cr.cursor() as cr:
                cat_id = create_categories(cr, categs)
            self.write({'category_id': cat_id})

    def _get_modules_to_load_domain(self):
        """≙ ``_get_modules_to_load_domain`` (``ir_module.py:347-349``)."""
        return [('state', '=', 'installed')]

    @assert_log_admin_access
    @api.model
    def button_reset_state(self):
        """≙ ``button_reset_state`` (``odoo19c: ir_module.py:495-501``)."""
        # reset the transient state for all modules in case the module
        # operation is stopped in an unexpected way.
        self.search([('state', '=', 'to install')]).state = 'uninstalled'
        self.search(
            [('state', 'in', ('to upgrade', 'to remove'))]).state = 'installed'
        return True

    @api.model
    def check_module_update(self):
        """≙ ``check_module_update`` (``odoo19c: ir_module.py:503-505``)."""
        return bool(self.sudo().search_count(
            [('state', 'in', ('to install', 'to upgrade', 'to remove'))],
            limit=1))

    def next(self):
        """≙ ``next`` (``odoo19c: ir_module.py:581-597``)."""
        Todos = self.env['ir.actions.todo']
        _logger.info('getting next %s', Todos)
        active_todo = Todos.search([('state', '=', 'open')], limit=1)
        if active_todo:
            _logger.info('next action is "%s"', active_todo.name)
            return active_todo.action_launch()
        return {
            'type': 'ir.actions.act_url',
            'target': 'self',
            'url': '/odoo',
        }

    @api.model
    @ormcache(cache='stable')
    def _installed(self):
        """≙ ``_installed`` (``odoo19c: ir_module.py:912-919``).

        Return the set of installed modules as a dictionary {name: id}.
        """
        return {
            module.name: module.id
            for module in self.sudo().search([('state', '=', 'installed')])
        }

    def downstream_dependencies(self, known_deps=None,
                                exclude_states=('uninstalled', 'uninstallable',
                                                'to remove')):
        """≙ ``downstream_dependencies`` (``odoo19c: ir_module.py:532-555``).

        Return the modules that directly or indirectly depend on the modules
        in `self`, and that satisfy the `exclude_states` filter.

        Los ``IN %s`` con tupla de la fuente son aquí ``= ANY(%s)`` y
        ``<> ALL(%s)`` con lista: psycopg 3 no adapta una tupla (ver la
        cabecera de ``_field_condition_to_sql`` en ``orm/fields.py``).
        """
        if not self:
            return self
        self.flush_model(['name', 'state'])
        self.env['ir.module.module.dependency'].flush_model(
            ['module_id', 'name'])
        known_deps = known_deps or self.browse()
        query = SQL(
            """ SELECT DISTINCT m.id
                FROM ir_module_module_dependency d
                JOIN ir_module_module m ON (d.module_id=m.id)
                WHERE
                    d.name = ANY(SELECT name from ir_module_module
                                 where id = ANY(%s)) AND
                    m.state <> ALL(%s) AND
                    m.id <> ALL(%s) """,
            list(self.ids), list(exclude_states),
            list(known_deps.ids or self.ids))
        new_deps = self.browse(
            [row[0] for row in self.env.execute_query(query)])
        missing_mods = new_deps - known_deps
        known_deps |= new_deps
        if missing_mods:
            known_deps |= missing_mods.downstream_dependencies(
                known_deps, exclude_states)
        return known_deps

    def upstream_dependencies(self, known_deps=None,
                              exclude_states=('installed', 'uninstallable',
                                              'to remove')):
        """≙ ``upstream_dependencies`` (``odoo19c: ir_module.py:557-580``).

        Return the dependency tree of modules of the modules in `self`, and
        that satisfy the `exclude_states` filter.
        """
        if not self:
            return self
        self.flush_model(['name', 'state'])
        self.env['ir.module.module.dependency'].flush_model(
            ['module_id', 'name'])
        known_deps = known_deps or self.browse()
        query = SQL(
            """ SELECT DISTINCT m.id
                FROM ir_module_module_dependency d
                JOIN ir_module_module m ON (d.module_id=m.id)
                WHERE
                    m.name = ANY(SELECT name from ir_module_module_dependency
                                 where module_id = ANY(%s)) AND
                    m.state <> ALL(%s) AND
                    m.id <> ALL(%s) """,
            list(self.ids), list(exclude_states),
            list(known_deps.ids or self.ids))
        new_deps = self.browse(
            [row[0] for row in self.env.execute_query(query)])
        missing_mods = new_deps - known_deps
        known_deps |= new_deps
        if missing_mods:
            known_deps |= missing_mods.upstream_dependencies(
                known_deps, exclude_states)
        return known_deps


class IrModuleDependency(models.BaseModel, TimeStampedModel):
    """Una arista ``depends`` declarada por el manifest de un addon.

    Tabla aparte y no un M2M a ``IrModule``, igual que la referencia: la
    dependencia se declara por **nombre**, y el nombre puede apuntar a un addon
    que todavía no está en el catálogo. Un M2M exigiría que el destino
    exista, y perdería justamente el caso que interesa detectar.

    **Divergencia declarada en** ``_log_access``. La referencia lo pone en
    ``False`` —*"inserts are done manually, create and write uid, dates are
    always null"*— y aquí la clase hereda ``TimeStampedModel``, que sí
    escribe esas columnas. No se retira: nuestra siembra **no** inserta a
    mano, pasa por el ORM, así que las columnas llevan un valor real y no el
    ``null`` que la fuente describe. El atributo se declara verbatim para que
    la divergencia sea greppeable, no para que el ORM lo obedezca.
    """

    _name = 'ir.module.module.dependency'
    _description = "Module dependency"
    _log_access = False   # ver la divergencia declarada en el docstring
    _allow_sudo_commands = False

    module_id = fields.Many2one(
        IrModule, on_delete=models.CASCADE, null=True, blank=True,
        related_name='+', db_column='module_id',
        help_text='El addon que declara la dependencia.',
    )
    name = fields.Char(
        db_index=True,
        help_text='Nombre técnico del addon del que depende.',
    )

    #: ≙ ``DEP_STATES`` (``odoo19c: ir_module.py:995``): los estados del módulo
    #: más ``unknown``, que es lo que vale una dependencia cuya contraparte no
    #: está en el catálogo. Se construye igual que allá —desde ``STATES``— para
    #: que añadir un estado al módulo no deje esta lista atrás.
    DEP_STATES = IrModule.STATES + [('unknown', 'Desconocido')]

    #: ≙ depend_id (odoo19c: ir_module.py:1012-1013): el módulo que
    #: corresponde a la dependencia, sin columna.
    depend_id = fields.Many2one(
        IrModule, string='Dependency', store=False,
        compute='_compute_depend', search='_search_depend',
        on_delete=models.DO_NOTHING, related_name='+')
    #: ≙ state (odoo19c: ir_module.py:1014).
    state = fields.Selection(
        DEP_STATES, string='Status', store=False, compute='_compute_state')

    auto_install_required = fields.Boolean(
        default=True,
        help_text='Odoo auto_install_required: si esta dependencia bloquea la '
                  'instalación automática del addon que la declara.',
    )

    class Meta:
        db_table = 'ir_module_module_dependency'
        unique_together = [('module_id', 'name')]
        ordering = ['name']
        verbose_name = 'Dependencia de módulo'
        verbose_name_plural = 'Dependencias de módulo'

    def __str__(self):
        return f'{self.module.name} → {self.name}'

    @api.depends('name')
    def _compute_depend(self):
        """≙ ``_compute_depend`` (``odoo19c: ir_module.py:1021-1030``).

        Resuelve el lote entero con una consulta e indexa por nombre: sin esa
        forma, resolver N aristas costaría N consultas. Una arista cuyo nombre
        no está en el catálogo queda vacía — el caso que justifica que la
        tabla guarde un nombre y no una FK.
        """
        # retrieve all modules corresponding to the dependency names
        names = {dep.name for dep in self}
        mods = self.env['ir.module.module'].search([('name', 'in', names)])

        # index modules by name, and assign dependencies
        name_mod = {mod.name: mod for mod in mods}
        for dep in self:
            dep.depend_id = name_mod.get(dep.name)

    def _search_depend(self, operator, value):
        """≙ ``_search_depend`` (``odoo19c: ir_module.py:1032-1036``).

        Traduce una búsqueda por módulo destino a una por nombre, que es la
        columna que esta tabla sí tiene.
        """
        if operator not in ('in', 'any'):
            return NotImplemented
        modules = self.env['ir.module.module'].browse(value)
        return [('name', 'in', modules.mapped('name'))]

    @api.depends('depend_id.state')
    def _compute_state(self):
        """≙ ``_compute_state`` (``odoo19c: ir_module.py:1038-1041``).

        Una arista huérfana es ``unknown``, no ``uninstalled``: "no sé si
        existe" es un hecho distinto de "está y no se instaló".
        """
        for dependency in self:
            dependency.state = dependency.depend_id.state or 'unknown'

    @classmethod
    def all_dependencies(cls, module_names):
        """≙ ``all_dependencies`` (``odoo19c: ir_module.py:1043-1060``).

        Cierre transitivo hacia abajo: ``{addon: [sus dependencias directas]}``
        para los nombres dados **y** para todo lo que alcancen. La fuente lo
        resuelve por oleadas —resolver las directas, encolar las nuevas,
        repetir— y esa forma se conserva: el grafo puede tener ciclos, y una
        recursión ingenua no terminaría.

        **Divergencia de mecanismo:** la fuente consulta con
        ``web_search_read``, que es su superficie RPC. Aquí es una consulta del
        ORM: el dato es el mismo y el canal no aporta nada al cálculo.
        """
        to_search = dict.fromkeys(module_names, True)
        result = {}

        while to_search:
            searching = list(to_search)
            edges = cls.objects.filter(
                module_id__name__in=searching
            ).values_list('module_id__name', 'name')
            to_search.clear()
            for module_name, dependency_name in edges:
                if (dependency_name not in result
                        and dependency_name not in to_search
                        and dependency_name not in searching):
                    to_search[dependency_name] = True
                result.setdefault(module_name, []).append(dependency_name)

        return result


class IrModuleExclusion(models.BaseModel, TimeStampedModel):
    """Una arista ``excludes`` — el addon que este otro no admite al lado.

    ≙ ``ir.module.module.exclusion`` (``odoo19c: ir_module.py:1065-1102``).
    Tabla aparte por la misma razón que la dependencia: la exclusión se declara
    por **nombre**, y el nombre puede apuntar a un addon ausente del catálogo.

    **Su lector existe aunque el instalador no.** Que aquí no se pueda instalar
    en caliente no borra el hecho que la tabla registra: que dos addons del
    árbol se declaran incompatibles. Ese hecho hoy no vive en ninguna parte —
    es la misma medición que fundó este archivo, aplicada a la otra arista.
    """

    _name = 'ir.module.module.exclusion'
    _description = "Module exclusion"
    _allow_sudo_commands = False

    module_id = fields.Many2one(
        IrModule, on_delete=models.CASCADE, null=True, blank=True,
        related_name='+', db_column='module_id',
        help_text='El addon que declara la exclusión.',
    )
    name = fields.Char(
        db_index=True,
        help_text='Nombre técnico del addon excluido.',
    )

    #: ≙ exclusion_id (odoo19c: ir_module.py:1077-1078).
    exclusion_id = fields.Many2one(
        IrModule, string='Exclusion Module', store=False,
        compute='_compute_exclusion', search='_search_exclusion',
        on_delete=models.DO_NOTHING, related_name='+')
    #: ≙ state (odoo19c: ir_module.py:1079).
    state = fields.Selection(
        IrModuleDependency.DEP_STATES, string='Status', store=False,
        compute='_compute_state')

    class Meta:
        db_table = 'ir_module_module_exclusion'
        unique_together = [('module_id', 'name')]
        ordering = ['name']
        verbose_name = 'Exclusión de módulo'
        verbose_name_plural = 'Exclusiones de módulo'

    @api.depends('name')
    def _compute_exclusion(self):
        """≙ ``_compute_exclusion`` (``odoo19c: ir_module.py:1082-1090``).

        Misma forma que ``_compute_depend`` de la dependencia, sobre la otra
        arista. La fuente las declara por separado y no las factoriza; se
        conserva esa separación en vez de inventar un mixin que allá no existe.
        """
        # retrieve all modules corresponding to the exclusion names
        names = {excl.name for excl in self}
        mods = self.env['ir.module.module'].search([('name', 'in', names)])

        # index modules by name, and assign dependencies
        name_mod = {mod.name: mod for mod in mods}
        for excl in self:
            excl.exclusion_id = name_mod.get(excl.name)

    def _search_exclusion(self, operator, value):
        """≙ ``_search_exclusion`` (``odoo19c: ir_module.py:1092-1096``)."""
        if operator not in ('in', 'any'):
            return NotImplemented
        modules = self.env['ir.module.module'].browse(value)
        return [('name', 'in', modules.mapped('name'))]

    @api.depends('exclusion_id.state')
    def _compute_state(self):
        """≙ ``_compute_state`` (``odoo19c: ir_module.py:1098-1102``)."""
        for exclusion in self:
            exclusion.state = exclusion.exclusion_id.state or 'unknown'

    def __str__(self):
        return f'{self.module.name} ⊥ {self.name}'
