"""Modelo ``ir.ui.menu`` — árbol de navegación podado por permisos.

Adaptación fiel de Odoo ``odoo/addons/base/models/ir_ui_menu.py``
(``odoo-tools@bf077302``, ``odoo19c:``). Vive en ``base`` por la misma razón
que allá: el árbol de menú es un **modelo de datos del núcleo**, no una feature
opcional.

**El mecanismo vive en el modelo, no en el controlador.** En la referencia,
``_visible_menu_ids`` / ``_filter_visible_menus`` / ``load_menus`` son métodos
de ``ir.ui.menu``; el controlador (``web/controllers/home.py:85``) es de tres
líneas y sólo llama ``request.env["ir.ui.menu"].load_web_menus(...)``. Con
``BaseModel`` aquí también: los métodos leen el usuario de ``self.env`` y
memorizan con ``ormcache``, que ``create``/``write``/``unlink`` vacían con
``registry.clear_cache()``. ``CapabilityPrunedMenuManager`` queda sólo para
``website.menu``, que comparte el podado (ver su docstring).

**Procedencia de cada campo** (izquierda la referencia, derecha lo nuestro):

===========================  ==================================================
``ir.ui.menu``               ``base.IrUiMenu``
===========================  ==================================================
``name``                     ``name`` — idéntico
``active``                   ``active`` — idéntico
``sequence`` (default 10)    ``sequence`` — idéntico
``parent_id`` (restrict)     ``parent`` — ``PROTECT`` es el ``ondelete``
                             ``restrict`` de la referencia
``child_id`` (One2many)      ``related_name='child'``
``web_icon``                 ``web_icon`` — idéntico
``complete_name`` (computed) ``complete_name`` — property, misma semántica y
                             mismo corte por nivel
``group_ids`` M2M            ``group`` FK **singular** → ``authz.Capability``
                             (DEC-11: aquí se autoriza por capacidad, no por
                             grupo; y una entrada de menú abre **una** cosa)
``action`` (Reference a
``ir.actions.*``)            ``route`` — la ruta del SPA. **No** se renombra a
                             ``action``: un campo con el nombre de la
                             referencia pero con contenido estructuralmente
                             distinto engaña más de lo que documenta
``parent_path``              idéntico; lo materializa ``save()`` y sostiene
                             ``child_of`` (``ir_ui_menu.py:28``)
``web_icon_data`` (Binary)   no se porta — el SPA resuelve el icono por nombre;
                             la referencia lo embebe en base64 en el payload
—                            ``key`` — cumple el papel del ``xmlid`` de Odoo:
                             identificador estable para el seed idempotente
===========================  ==================================================

**Este modelo es SÓLO el menú del backoffice.** La referencia no tiene ningún
campo de audiencia en ``ir.ui.menu`` (medido: 0 hits de
``audience``/``portal``/``frontend``/``backend``); separa por **modelo
distinto** — el menú de la cara pública es ``website.menu``, en el addon
``website``. Aquí se replica esa partición: el menú de la cuenta del comprador
vive en ``website.WebsiteMenu``. El campo ``audience`` que tenía el modelo
anterior era una invención nuestra que colapsaba los dos.

**Sobre el gate y el destino.** La referencia declara en el ``help`` de
``group_ids``: *"If this field is empty, Odoo will compute visibility based on
the related object's read access."* El gate declarativo es un **pre-filtro**;
la visibilidad real la decide el acceso al **destino** — ``_visible_menu_ids``
resuelve el ``action``, saca su modelo y llama
``ir.model.access.check(model, 'read')``. **No hay un segundo campo**, y aquí
tampoco: ``group`` lleva la capacidad que enforce el endpoint de ``route``, no
la del ítem. Así lo siembra ``seed_menu``.
"""
from collections import defaultdict
import re

from django.core.cache import cache

import api
import models
from addons.base.models.timestamped_mixin import TimeStampedModel
from exceptions import ValidationError
from orm.environments import env
from orm.models import AccessManager, _parent_store_update
from tools.cache import ormcache

MENU_ITEM_SEPARATOR = "/"
NUMBER_PARENS = re.compile(r"\(([0-9]+)\)")

#: Código que, dentro de un conjunto de capacidades, abre todas las puertas:
#: es el ``has_capability`` del superadmin (``authz/resolution.py``). Lo
#: añade ``res.users._get_capability_codes`` (``authz``), que es la clave
#: de :meth:`IrUiMenu._visible_menu_ids` en lugar de ``_get_group_ids``.
ANY_CAPABILITY = '*'

_MENU_CACHE_PREFIX = 'ir_ui_menu:visible'
_MENU_CACHE_EPOCH_KEY = 'ir_ui_menu:epoch'
_MENU_CACHE_TTL = 300


def _menu_epoch():
    """Contador que invalida el caché entero al mutar el árbol.

    La referencia llama ``self.env.registry.clear_cache()`` en ``create`` /
    ``write`` / ``unlink`` (``ir_ui_menu.py:152,159,179``). Aquí no hay
    registry, así que la invalidación global se hace versionando la clave: al
    mutar una fila el epoch sube y todas las entradas previas quedan
    inalcanzables sin recorrer el keyspace.
    """
    epoch = cache.get(_MENU_CACHE_EPOCH_KEY)
    if epoch is None:
        epoch = 1
        cache.set(_MENU_CACHE_EPOCH_KEY, epoch, None)
    return epoch


def _bump_menu_epoch():
    try:
        cache.incr(_MENU_CACHE_EPOCH_KEY)
    except ValueError:
        # La clave no existía todavía: sembrarla ya deja el caché coherente.
        cache.set(_MENU_CACHE_EPOCH_KEY, 1, None)


def _capability_allows(code, capabilities):
    """Si ``capabilities`` abre la puerta ``code`` de un ítem de menú.

    Sin código, el ítem no tiene puerta. Un sustantivo graduado (sin punto)
    se abre con su lectura (``noun.view``); una acción nombrada (con punto),
    con la propia capacidad. ``ANY_CAPABILITY`` abre todas.
    """
    if code is None or ANY_CAPABILITY in capabilities:
        return True
    needed = code if '.' in code else f'{code}.view'
    return needed in capabilities


def _prune_visible(items, capabilities):
    """Los ids visibles de ``items``: el podado que comparten
    ``ir.ui.menu._visible_menu_ids`` y el manager de ``website.menu``.

    ≙ el bucle de ``_visible_menu_ids`` (``odoo19c: ir_ui_menu.py:120-133``):
    sólo un ítem con destino es visible por sí mismo, y arrastra a sus
    ancestros; un contenedor entra sólo arrastrado. ``items`` tiene que traer
    a todos los ancestros posibles de cada ítem.
    """
    by_id = {item.pk: item for item in items}
    visible = set()
    for item in items:
        code = item.group.code if item.group_id else None
        if item.is_section or not _capability_allows(code, capabilities):
            continue
        node = item
        while node is not None and node.pk not in visible:
            visible.add(node.pk)
            node = by_id.get(node.parent_id)
    return frozenset(visible)


class CapabilityPrunedMenuManager(AccessManager):
    """Manager con el mecanismo de podado de ``website.menu``.

    ``ir.ui.menu`` ya lleva estos métodos como recordset, con la firma de la
    fuente (``IrUiMenu`` abajo). El podado mismo es uno, en
    :func:`_prune_visible`; aquí queda la forma que recibe el usuario y sus
    capacidades como argumentos, porque ``website.menu`` no tiene
    ``_visible_menu_ids`` en la fuente.

    Nombres alineados uno a uno con la referencia, **guion bajo incluido**:
    ``_visible_menu_ids``, ``_filter_visible_menus`` y ``load_menus``. Los
    dos primeros nacieron aquí sin él —promoviendo a API pública lo que la
    fuente reserva—; se corrigió al medir que Enterprise extiende
    ``_visible_menu_ids`` por su nombre privado
    (``porte-completo-no-parcial.md``, «el guion bajo se porta»).

    **Compartido entre los dos modelos de menú, y por qué.** La referencia
    tiene dos implementaciones distintas porque sus contextos difieren:
    ``ir.ui.menu._visible_menu_ids`` consulta ``ir.model.access`` del modelo de
    la acción, mientras que ``website.menu._compute_visible`` sólo mira si la
    página está publicada (su podado por ``group_ids`` lo hace el template
    QWeb). En este árbol **ambos menús se podan por capacidad**, así que el
    algoritmo es literalmente el mismo y separarlo en dos copias sería
    duplicación sin diferencia. La divergencia se declara aquí en vez de
    esconderse.
    """

    def _load_menus_blacklist(self):
        """≙ ``_load_menus_blacklist`` (``odoo19c: ir_ui_menu.py:209-211``).

        Los ids que **no** se sirven aunque el usuario los pudiera ver. La
        fuente lo declara devolviendo ``[]`` y lo consume antes de filtrar por
        visibilidad (``:237-241``): es un punto de extensión puro, cuyo cuerpo
        aquí es el mismo vacío.

        **Se declara aunque nadie lo extienda todavía.** Enterprise 19 lo
        extiende **7 veces**, más que ningún otro símbolo de ``ir.ui.menu``
        (tarea #67), y cada addon **suma** sus ids a los del ``super()``. Sin
        base que extender, dos addons que lo declararan se pisarían — el mismo
        defecto que ``SELF_READABLE_FIELDS`` tenía antes de :ref:`h-api-819`,
        y por eso se cierra con él y no cuando aparezca el primer consumidor.

        El punto está en el **queryset** porque el filtro que lo consume
        también lo está; una extensión lo sobreescribe sobre la clase, igual
        que ``hr`` hace con las listas de ``res.users``.

        **La caché no lo ve, y hay que decirlo.** La clave de
        :meth:`_visible_menu_ids` se compone de la generación y del conjunto de
        capacidades; la lista negra **no** entra en ella. Es correcto mientras
        sea estática por instalación —un addon la fija al cargarse— y deja de
        serlo el día que alguien la calcule por usuario o por empresa. Ese día
        la lista entra en la clave; hasta entonces, un cambio se propaga
        renovando la generación, que es lo que ya hace cualquier escritura de
        menú.
        """
        return []

    def _visible_menu_ids(self, user, capabilities, superadmin=False):
        """Ids de los ítems visibles para ``user`` (``_visible_menu_ids``).

        Cacheado por **conjunto de capacidades**, no por usuario — igual que la
        referencia cachea por ``frozenset(user._get_group_ids())``
        (``ir_ui_menu.py:74``). Mil usuarios con el mismo perfil comparten una
        entrada. La clave *es* el input del cálculo, así que un cambio de
        permisos produce otra clave por construcción: no puede servir de más.

        Dos filtros, como la referencia:

        1. **Por el sujeto** — el ítem pasa si no declara ``group`` o si el
           usuario tiene esa capacidad. Un sustantivo graduado (sin punto)
           gatea por lectura (``noun.view``); una acción nombrada (con punto),
           por membresía.
        2. **Por el destino** — ``group`` lleva la capacidad que enforce el
           endpoint de ``route``, no la del ítem (ver el docstring del módulo).
           Un menú visible cuyo destino daría 403 enseña que la funcionalidad
           existe, que es justo lo que el podado evita.

        Y la **regla de ancestros**: un ítem visible arrastra a sus padres; un
        contenedor sin descendiente visible se descarta.
        """
        key = (
            f'{_MENU_CACHE_PREFIX}:{_menu_epoch()}:'
            f'{self.model._meta.db_table}:'
            f'{"su" if superadmin else hash(frozenset(capabilities))}'
        )
        cached = cache.get(key)
        if cached is not None:
            return cached

        # La fuente descuenta la lista negra ANTES de filtrar por
        # visibilidad (``odoo19c: ir_ui_menu.py:237-241``): un id vetado no
        # entra aunque el usuario tuviera la capacidad.
        items = list(
            self.filter(active=True)
            .exclude(pk__in=self._load_menus_blacklist())
            .select_related('group')
            .order_by('parent_id', 'sequence', 'id')
        )
        if superadmin:
            capabilities = frozenset(capabilities) | {ANY_CAPABILITY}
        visible = _prune_visible(items, capabilities)
        cache.set(key, visible, _MENU_CACHE_TTL)
        return visible

    def _filter_visible_menus(self, user, capabilities, superadmin=False):
        """Los ítems visibles, ya materializados
        (``_filter_visible_menus``)."""
        visible = self._visible_menu_ids(user, capabilities, superadmin)
        return list(
            self.filter(pk__in=visible)
            .select_related('group')
            .order_by('parent_id', 'sequence', 'id')
        )

    def load_menus(self, user, capabilities, superadmin=False):
        """Diccionario **plano** de los menús visibles (``load_menus``).

        Réplica de la forma de la referencia (``ir_ui_menu.py:236-313``): un
        dict indexado por id, ``children`` como lista de ids, ``app_id``
        propagado a cada descendiente, y la entrada ``root``. Tres decisiones
        que se copian tal cual:

        - **plano con ids**, no anidado: el cliente indexa sin recorrer;
        - **``app_id`` propagado**: cada nodo sabe a qué aplicación raíz
          pertenece sin subir por ``parent``;
        - **segundo filtro post-ensamblado**: si el padre se podó, el huérfano
          se descarta (*"Filter out menus not related to an app"*).

        El endpoint ``me/menu/`` **no** sirve hoy esta forma — devuelve el
        árbol anidado que ya consume el SPA. Migrarlo es un cambio del contrato
        público, que se decide aparte y toca ``kaupamex-ui``; no se hace de
        rebote al adaptar el modelo.
        """
        menus = self._filter_visible_menus(user, capabilities, superadmin)

        children_by_parent = {}
        for menu in menus:
            children_by_parent.setdefault(menu.parent_id, []).append(menu.pk)

        app_info = {}

        def _set_app_id(app_id, menu_id):
            app_info[menu_id] = app_id
            for child_id in children_by_parent.get(menu_id, []):
                _set_app_id(app_id, child_id)

        for root_id in children_by_parent.get(None, []):
            _set_app_id(root_id, root_id)

        menus_dict = {
            menu.pk: {
                'id': menu.pk,
                'name': menu.name,
                'app_id': app_info[menu.pk],
                'route': menu.route,
                'web_icon': menu.web_icon,
                'key': menu.key,
                'capability': menu.group.code if menu.group_id else None,
                'children': children_by_parent.get(menu.pk, []),
            }
            for menu in menus
            if menu.pk in app_info
        }
        menus_dict['root'] = {
            'id': False,
            'name': 'root',
            'children': children_by_parent.get(None, []),
        }
        return menus_dict

    def load_menus_tree(self, user, capabilities, superadmin=False):
        """Las raíces visibles, con ``_visible_children`` anidado en cada nodo.

        Misma entrada que ``load_menus`` y mismo podado; cambia sólo la
        **forma** de salida — anidada en vez de plana. Existe porque el
        consumidor es un SPA React que renderiza el árbol directo, mientras
        que el cliente OWL de la referencia indexa por id. Vive aquí, con el
        resto del mecanismo, para que el controlador siga siendo thin.
        """
        menus = self._filter_visible_menus(user, capabilities, superadmin)

        children_by_parent = {}
        for menu in menus:
            children_by_parent.setdefault(menu.parent_id, []).append(menu)

        def build(parent_id):
            out = []
            for menu in children_by_parent.get(parent_id, []):
                menu._visible_children = build(menu.pk)
                out.append(menu)
            return out

        return build(None)


class IrUiMenu(models.BaseModel, TimeStampedModel):
    """Entrada del árbol de menú (``ir.ui.menu``).

    Una **sección** es un nodo sin ``route``: no se muestra por sí misma, sólo
    si le sobrevive algún descendiente visible. Es la regla de ancestros de la
    referencia (``ir_ui_menu.py:132-136``), que evita que una carpeta vacía
    delate la existencia de lo que hay debajo.

    El podado **no es cosmético**: un menú que se dibuja y luego se oculta en
    el cliente filtra la existencia de la funcionalidad; uno que no se envía,
    no.

    Los atributos de clase son los cinco de la fuente
    (``odoo19c: ir_ui_menu.py`` — ``atributos-de-clase-de-modelo.md``).
    ``_parent_store`` declara el árbol materializado, cuyo ``parent_path`` aquí
    lo mantiene ``save()``; ``_order`` convive con ``Meta.ordering``.

    Pendiente de esta adopción, con su sucesor en
    ``designs/basemodel-adoption-ir-ui-menu.md``: ``group_ids``, ``action``,
    ``web_icon_data`` (con ``_read_image`` y ``_compute_web_icon_data``),
    ``name`` traducible, ``complete_name`` como campo calculado, ``copy``
    (``key`` hace de xmlid y es único: copiarlo choca) y el ``debug`` de la
    sesión.
    """

    _name = 'ir.ui.menu'
    _description = 'Menu'
    _order = 'sequence,id'
    _parent_store = True
    _allow_sudo_commands = False

    name = models.CharField(max_length=80, verbose_name='Menú')
    active = models.BooleanField(default=True, verbose_name='Activa')
    sequence = models.PositiveIntegerField(
        default=10, verbose_name='Secuencia')
    parent = models.ForeignKey(
        'self', on_delete=models.PROTECT, null=True, blank=True,
        related_name='child', verbose_name='Menú padre',
        help_text='Null = sección de nivel 0.',
    )
    group = models.ForeignKey(
        'authz.Capability', on_delete=models.PROTECT, null=True, blank=True,
        related_name='menu_items', verbose_name='Capacidad requerida',
        help_text=(
            'Odoo group_ids. Lleva la capacidad que enforce el endpoint del '
            'destino, no la del ítem: sin ella el menú mostraría una entrada '
            'que al pulsarla da 403. Null en secciones.'
        ),
    )
    route = models.CharField(
        max_length=160, blank=True, default='', verbose_name='Ruta SPA',
        help_text=(
            "Odoo action. Ruta del router React (p.ej. '/admin/products'); "
            'vacío en secciones.'
        ),
    )
    web_icon = models.CharField(
        max_length=40, blank=True, default='', verbose_name='Icono',
        help_text='Odoo web_icon. Nombre que el SPA resuelve con su librería.',
    )
    key = models.CharField(
        max_length=80, unique=True, verbose_name='Clave',
        help_text='Odoo xmlid. Slug estable del item, para seed idempotente.',
    )

    objects = AccessManager()

    class Meta:
        db_table = 'ir_ui_menu'
        verbose_name = 'Entrada de menú'
        verbose_name_plural = 'Entradas de menú'
        ordering = ['sequence', 'id']
        indexes = [
            models.Index(fields=['parent', 'sequence']),
        ]

    def __str__(self):
        return self.complete_name

    def save(self, *args, **kwargs):
        """Guarda, mantiene ``parent_path`` y vacía las cachés del registro.

        El camino lo mantiene el ORM en la referencia (``_parent_store_create``
        y ``_parent_store_update``, ``odoo19c: odoo/orm/models.py:4961-5054``):
        al crear, el prefijo del padre más el propio id; al cambiar de padre,
        el mismo ``UPDATE`` del subárbol, que aquí ya porta
        :func:`orm.models._parent_store_update`. Una fila sin camino todavía
        (la migración lo rellena) se calcula sola, porque el ``LIKE`` del
        subárbol con un prefijo vacío alcanzaría la tabla entera.

        ``clear_cache`` repite aquí lo que ``create``/``write`` hacen en la
        fuente, porque ``objects.create`` (``seed_menu``, el asistente de
        menú) persiste sin pasar por ellos.
        """
        stored = (type(self)._base_manager.filter(pk=self.pk)
                  .values_list('parent_id', 'parent_path').first()
                  if self.pk is not None else None)
        super().save(*args, **kwargs)
        if stored and stored[1] and stored[0] != self.parent_id:
            _parent_store_update(self)
        else:
            prefix = self.parent.parent_path if self.parent_id else ''
            path = f'{prefix}{self.pk}/'
            if path != self.parent_path:
                self.parent_path = path
                super().save(update_fields=['parent_path'])
        env().registry.clear_cache()

    def delete(self, *args, **kwargs):
        # ``unlink`` de la referencia vacía las cachés (``ir_ui_menu.py:186``).
        result = super().delete(*args, **kwargs)
        env().registry.clear_cache()
        return result

    @property
    def complete_name(self):
        """Ruta completa del menú (``ir.ui.menu.complete_name``).

        ≙ ``_compute_complete_name`` (``odoo19c: base/models/ir_ui_menu.py``).
        """
        return self._get_full_name()

    def _get_full_name(self, level=6):
        """Nombre completo hasta cierto nivel; corta con ``'...'`` al agotarlo.

        El corte no es decorativo: acota el recorrido si el árbol quedara
        accidentalmente circular. Va verbatim de la referencia (``:48-55``).
        """
        if level <= 0:
            return '...'
        if self.parent_id:
            return ((self.parent._get_full_name(level - 1) or "")
                    + MENU_ITEM_SEPARATOR + (self.name or ""))
        return self.name

    @property
    def is_section(self):
        """Un nodo sin ``route`` es contenedor: no se muestra por sí solo."""
        return not self.route

    @api.constrains('parent')
    def _check_parent_id(self):
        """≙ ``_check_parent_id`` (``odoo19c: ir_ui_menu.py:68-71``)."""
        if self._has_cycle():
            raise ValidationError(
                self.env._('Error! You cannot create recursive menus.'))

    @api.model
    @ormcache('self._menu_capability_codes()', 'debug')
    def _visible_menu_ids(self, debug=False):
        """Ids de los ítems visibles para el usuario del entorno. — ≙
        ``_visible_menu_ids`` (``odoo19c: ir_ui_menu.py:73-135``).

        La clave es la de la fuente con la autorización de este árbol: el
        conjunto de capacidades del usuario (DEC-11) en lugar de sus grupos,
        así que mil usuarios con el mismo perfil comparten una entrada. Los
        menús se leen con ``with_context({})`` ordenados por ``id``, y el
        podado (filtro por sujeto y regla de ancestros) es
        :func:`_prune_visible`. ``debug`` sólo entra en la clave: la fuente
        lo usa para descontar ``base.group_no_one``, que aquí no existe
        (sucesor ``request-session-debug-0397``).
        """
        menus = self.with_context({}).search([], order='id').sudo()
        return _prune_visible(list(menus), self._menu_capability_codes())

    def _menu_capability_codes(self):
        """Las capacidades del usuario del entorno: la clave de
        :meth:`_visible_menu_ids`, que en la fuente es
        ``frozenset(self.env.user._get_group_ids())`` (``:74``). Sin espejo
        (clase E): aquí ``env.user`` es ``None`` cuando no actúa nadie (fuera
        de una petición), y entonces el conjunto es vacío, el mismo criterio
        que ``export_data`` y ``ir_module`` aplican a ``user is not None``."""
        user = self.env.user
        if user is None:
            return frozenset()
        return frozenset(user._get_capability_codes())

    def _filter_visible_menus(self):
        """Los de ``self`` que el usuario ve. — ≙ ``_filter_visible_menus``
        (``odoo19c: ir_ui_menu.py:137-143``); ``debug`` es ``False`` (ver
        :meth:`_visible_menu_ids`)."""
        visible_ids = self._visible_menu_ids(False)
        return self.filtered(lambda menu: menu.id in visible_ids)

    def _compute_display_name(self):
        """≙ ``_compute_display_name`` (``odoo19c: ir_ui_menu.py:145-148``)."""
        for menu in self:
            menu.display_name = menu._get_full_name()

    @api.model_create_multi
    @classmethod
    def create(cls, vals_list):
        """≙ ``create`` (``odoo19c: ir_ui_menu.py:150-156``), sin
        ``web_icon_data`` (sucesor ``ir-ui-menu-web-icon-data-0397``)."""
        env().registry.clear_cache()
        return super().create(vals_list)

    def write(self, vals):
        """≙ ``write`` (``odoo19c: ir_ui_menu.py:158-162``), sin
        ``web_icon_data``."""
        self.env.registry.clear_cache()
        return super().write(vals)

    def unlink(self):
        """≙ ``unlink`` (``odoo19c: ir_ui_menu.py:179-188``): los hijos
        directos suben a la raíz antes de borrar, porque ``parent`` es
        ``PROTECT`` (el ``restrict`` de la fuente)."""
        direct_children = self.with_context(active_test=False).search(
            [('parent', 'in', self.ids)])
        direct_children.write({'parent': False})
        self.env.registry.clear_cache()
        return super().unlink()

    @api.model
    def get_user_roots(self):
        """Las raíces que el usuario ve. — ≙ ``get_user_roots``
        (``odoo19c: ir_ui_menu.py:201-208``)."""
        return self.search([('parent', '=', False)])._filter_visible_menus()

    def _load_menus_blacklist(self):
        """≙ ``_load_menus_blacklist`` (``odoo19c: ir_ui_menu.py:210-211``).

        Los ids que **no** se sirven aunque el usuario los pudiera ver.
        Enterprise 19 lo extiende 7 veces y cada addon **suma** sus ids a los
        del ``super()``; aquí lo extienden ``hr`` y ``hr_recruitment``. Lo
        consume :meth:`load_menus` antes de filtrar por visibilidad, igual
        que la fuente (``:237-241``), así que no entra en la clave de
        :meth:`_visible_menu_ids`.
        """
        return []

    @api.model
    @ormcache('self.env.uid', 'self.env.lang')
    def load_menus_root(self):
        """≙ ``load_menus_root`` (``odoo19c: ir_ui_menu.py:213-232``), con
        los campos de este árbol (``route`` en lugar de ``action``, sin
        ``web_icon_data``)."""
        fields = ['name', 'sequence', 'parent', 'route']
        menu_roots = self.get_user_roots()
        menu_roots_data = menu_roots.read(fields) if menu_roots else []

        menu_root = {
            'id': False,
            'name': 'root',
            'parent_id': [-1, ''],
            'children': menu_roots_data,
            'all_menu_ids': menu_roots.ids,
        }

        xmlids = menu_roots._get_menuitems_xmlids()
        for menu in menu_roots_data:
            menu['xmlid'] = xmlids.get(menu['id'], '')

        return menu_root

    def _visible_for_load(self):
        """Los menús visibles menos la lista negra, como los toma
        ``load_menus`` (``odoo19c: ir_ui_menu.py:237-241``)."""
        blacklisted_menu_ids = self._load_menus_blacklist()
        return self.search(
            [('id', 'not in', blacklisted_menu_ids)],
        )._filter_visible_menus()

    @api.model
    @ormcache('self.env.uid', 'debug', 'self.env.lang')
    def load_menus(self, debug):
        """Diccionario **plano** de los menús visibles. — ≙ ``load_menus``
        (``odoo19c: ir_ui_menu.py:234-313``).

        Las tres decisiones de la forma se copian: plano con ids, ``app_id``
        propagado a cada descendiente, y el segundo filtro que descarta al
        huérfano cuyo padre se podó. Cada nodo lleva ``route``, ``key`` y
        ``capability`` en lugar de ``action_*`` y ``web_icon_data*``
        (sucesores ``ir-ui-menu-action-reference-0397`` y
        ``ir-ui-menu-web-icon-data-0397``).
        """
        visible_menus = self._visible_for_load()

        children_dict = defaultdict(list)
        for menu in visible_menus:
            children_dict[menu.parent_id or False].append(menu.id)

        app_info = {}

        def _set_app_id(menu_app_id, menu_id):
            app_info[menu_id] = menu_app_id
            for child_id in children_dict[menu_id]:
                _set_app_id(menu_app_id, child_id)

        for root_menu_id in children_dict[False]:
            _set_app_id(root_menu_id, root_menu_id)

        visible_menus = visible_menus.filtered(
            lambda menu: menu.id in app_info)
        xmlids = visible_menus._get_menuitems_xmlids()

        menus_dict = {}
        for menu in visible_menus:
            menus_dict[menu.id] = {
                'id': menu.id,
                'name': menu.name,
                'app_id': app_info[menu.id],
                'route': menu.route,
                'web_icon': menu.web_icon,
                'key': menu.key,
                'xmlid': xmlids.get(menu.id, ""),
                'capability': menu.group.code if menu.group_id else None,
                'children': children_dict[menu.id],
            }

        menus_dict['root'] = {
            'id': False,
            'name': 'root',
            'children': children_dict[False],
        }
        return menus_dict

    @api.model
    def load_menus_tree(self):
        """Las raíces visibles, con ``_visible_children`` anidado en cada nodo.

        Misma entrada y mismo podado que :meth:`load_menus`; cambia sólo la
        **forma** de salida, anidada en vez de plana, porque el consumidor es
        un SPA React que renderiza el árbol directo. Sin espejo en la fuente
        (clase E).
        """
        menus = sorted(self._visible_for_load(),
                       key=lambda menu: (menu.parent_id or 0, menu.sequence,
                                         menu.id))

        children_by_parent = {}
        for menu in menus:
            children_by_parent.setdefault(menu.parent_id, []).append(menu)

        def build(parent_id):
            out = []
            for menu in children_by_parent.get(parent_id, []):
                menu._visible_children = build(menu.id)
                out.append(menu)
            return out

        return build(None)

    def _get_menuitems_xmlids(self):
        """``{id: xmlid}`` de los menús de ``self``. — ≙
        ``_get_menuitems_xmlids`` (``odoo19c: ir_ui_menu.py:315-324``).

        ``key`` cumple aquí el papel del xmlid (ver la tabla de procedencia
        del módulo), así que se lee del propio registro en lugar de
        ``ir.model.data``.
        """
        return {menu.id: menu.key for menu in self}

    parent_path = models.CharField(
        max_length=255, blank=True, default='', db_index=True,
        verbose_name='Ruta de ancestros',
        help_text=("Odoo parent_path (index=True). Ruta materializada "
                   "'1/4/9/'."),
    )
