"""``tools.misc`` — espejo de ``odoo/tools/misc.py``
(sólo símbolos con consumidor).

Regla de este archivo: cada símbolo llega aquí cuando un addon portado lo
importa (``from tools.misc import X``, espejo de ``from odoo.tools.misc
import X``), y **antes de portarlo se decide** si Django/DRF/stdlib ya lo
resuelven (directiva ejecutor 2026-08-02). La decisión queda en el docstring
del símbolo.

**Corregida 2026-11-03.** La cláusula «no se porta por completitud» la
supera la directiva vigente de ``completar-raiz-orm``: un contrato aplicable
no se excluye porque todavía no tenga consumidor portado. La decisión de si
el stack ya lo trae se sigue tomando; la de esperar a un consumidor, no.

Adaptado de Odoo Community ``odoo/tools/misc.py`` (LGPL-3) — atribución y
aviso de licencia preservados (DEC-KX-03).
"""
import base64
import collections
import enum
import hashlib
import hmac as hmac_lib
import json
import logging
import os
import re
import sys
import tempfile
import threading
import time
import traceback
import typing
import unicodedata
import warnings
import zlib
from collections import defaultdict
from collections.abc import (Callable, Iterable, Iterator, Mapping,
                             MutableMapping, MutableSet, Reversible)
from contextlib import ContextDecorator, contextmanager
from difflib import HtmlDiff
from functools import reduce, wraps
from itertools import islice, repeat, starmap
from operator import itemgetter

import datetime
import zoneinfo

import babel
import babel.dates
from django.apps import apps
from django.db import DEFAULT_DB_ALIAS, connections
from django.db import models as django_models
from django.utils import formats as django_formats
from django.utils.html import escape as django_html_escape
from lxml import etree

import modules.module
from tools import config
from tools.float_utils import float_round
from tools.which import which

_logger = logging.getLogger(__name__)

# Formatos de fecha del servidor — verbatim de la referencia
# (``odoo19c: odoo/tools/misc.py:535-542``). Son el formato en que la fuente
# serializa una fecha o un instante hacia el cliente y hacia el fichero de
# datos, y con el que ``fields.Date.to_date``/``to_string`` convierten.
#
# Se portan aunque PostgreSQL guarde ``date``/``timestamp`` nativos: el
# formato no gobierna la columna, gobierna la **cadena** — el valor que llega
# en un CSV de localización o en un XML de datos viene con esta forma, y sin
# la constante cada consumidor la escribiría a mano.
DEFAULT_SERVER_DATE_FORMAT = "%Y-%m-%d"
DEFAULT_SERVER_TIME_FORMAT = "%H:%M:%S"
DEFAULT_SERVER_DATETIME_FORMAT = "%s %s" % (
    DEFAULT_SERVER_DATE_FORMAT,
    DEFAULT_SERVER_TIME_FORMAT)

# ``DATE_LENGTH`` — el recorte que ``to_date`` aplica antes de ``strptime``
# (``odoo19c: odoo/tools/misc.py:544``). Se calcula, no se escribe: la
# referencia lo deriva del propio formato para que los dos no puedan divergir.
DATE_LENGTH = len(datetime.date.today().strftime(DEFAULT_SERVER_DATE_FORMAT))

# ``DATETIME_FORMATS_MAP`` — verbatim de la referencia
# (``odoo19c: odoo/tools/misc.py:544-586``). El ``strftime`` de Python sólo
# admite las directivas que la ``libc`` de la plataforma provee; el mapa las
# reduce a las del C89, disponibles en toda implementación. Lo consume
# ``res.lang`` para rechazar el formato que no sobreviviría al viaje de ida y
# vuelta (``_disallowed_datetime_patterns``).
DATETIME_FORMATS_MAP = {
    '%C': '',                      # siglo
    '%D': '%m/%d/%Y',              # modificado %y->%Y
    '%e': '%d',
    '%E': '',                      # modificador especial
    '%F': '%Y-%m-%d',
    '%g': '%Y',                    # modificado %y->%Y
    '%G': '%Y',
    '%h': '%b',
    '%k': '%H',
    '%l': '%I',
    '%n': '\n',
    '%O': '',                      # modificador especial
    '%P': '%p',
    '%R': '%H:%M',
    '%r': '%I:%M:%S %p',
    '%s': '',                      # segundos desde la época
    '%T': '%H:%M:%S',
    '%t': ' ',                     # tabulador
    '%u': ' %w',
    '%V': '%W',
    '%y': '%Y',                    # %y funciona pero es ambiguo; se usa %Y
    '%+': '%Y-%m-%d %H:%M:%S',

    # ``%Z`` causa al menos dos problemas, y por eso se retira entero:
    #  - los nombres de huso que se usan no siempre los reconoce ``strptime``,
    #    así que la conversión no es reversible en ambos sentidos;
    #  - ``strftime`` lo sustituye por cadena vacía cuando el ``datetime`` no
    #    trae ``tzinfo``, y la cadena resultante ya no parsea contra el mismo
    #    formato.
    '%z': '',
    '%Z': '',
}

# Variables de tipo de la referencia (``odoo19c: odoo/tools/misc.py:70-72``),
# que las declara para los genéricos de esta misma familia de colecciones.
K = typing.TypeVar('K')
T = typing.TypeVar('T')

# ``Sentinel``/``SENTINEL`` — el centinela de "parámetro no dado", verbatim de
# la referencia (``odoo19c: odoo/tools/misc.py:131-136``). Se porta porque
# ``tools.lru.LRU`` lo consume para distinguir "no hay default" de ``None``,
# igual que allá: ``None`` es un valor legítimo de caché y no puede servir de
# marca de ausencia.


class Sentinel(enum.Enum):
    """Clase para tipar parámetros cuyo default es un centinela."""
    SENTINEL = -1


SENTINEL = Sentinel.SENTINEL


# ``consteq`` — comparación en tiempo constante.
#
# La referencia lo define como alias del stdlib (``misc.py:1668``:
# ``consteq = hmac_lib.compare_digest``). No hay nada que portar: se replica
# el mismo alias. Django ofrece ``django.utils.crypto.constant_time_compare``,
# que es un wrapper de esta misma función — se usa el stdlib directo, igual
# que la referencia.
consteq = hmac_lib.compare_digest


class ReadonlyDict(Mapping[K, T], typing.Generic[K, T]):
    """Mapa inmodificable, ni siquiera con ``dict.update`` — ≙
    ``misc.py:1671-1706``.

    Se parece a un ``frozendict``, con una desventaja y una ventaja:

    - ``dict.update`` funciona sobre un ``frozendict`` y **no** sobre un
      ``ReadonlyDict``;
    - ``json.dumps`` conoce un ``frozendict`` de serie y **no** conoce un
      ``ReadonlyDict``.

    Las dos salen del mismo hecho: ``frozendict`` hereda de ``dict`` y
    ``ReadonlyDict`` hereda de ``collections.abc.Mapping``. Según lo que haga
    falta —impedir de verdad que el mapa se modifique, por seguridad, o que
    ``json.dumps`` lo acepte— se elige uno u otro.

    Aquí se porta el estricto, y su precio se paga en
    :func:`tools.json.json_default`, que le da su propia rama.

    ``types.MappingProxyType`` del stdlib **no** lo sustituye: es una vista
    sobre el diccionario original, así que mutar el original cambia lo que la
    vista muestra. Aquí ``__init__`` copia (``dict(data)``), que es lo que
    hace inmodificable al resultado y no sólo a su interfaz.

    Ejemplo::

        data = ReadonlyDict({'foo': 'bar'})
        data['baz'] = 'xyz'                 # lanza excepción
        data.update({'baz': 'xyz'})         # lanza excepción
        dict.update(data, {'baz': 'xyz'})   # lanza excepción
    """
    __slots__ = ('_data__',)

    def __init__(self, data):
        self._data__ = dict(data)

    def __contains__(self, key: K):
        return key in self._data__

    def __getitem__(self, key: K) -> T:
        return self._data__[key]

    def __len__(self):
        return len(self._data__)

    def __iter__(self):
        return iter(self._data__)


def str2bool(s, default=None):
    """Interpreta un string como booleano. ≙ ``odoo/tools/misc.py:493-517``.

    Decisión de equivalencia (medida 2026-08-02): no hay sustituto instalado
    con contrato público —

    - ``distutils.util.strtobool`` se eliminó del stdlib en Python 3.12.
    - DRF trae **exactamente el mismo vocabulario** en
      ``rest_framework.fields.BooleanField.TRUE_VALUES/FALSE_VALUES``
      (verificado: ``{'y','yes','1','true','t','on'}`` /
      ``{'n','no','0','false','f','off'}``), pero es un detalle interno de un
      serializer-field, no una utilidad importable para leer parámetros.

    Se porta fiel (sin el ``DeprecationWarning`` de tipos no-str: aquí un
    no-str sin default es directamente ``ValueError``). El consumidor
    principal es la lectura de ``SystemParameter`` (≙ ``get_param``).
    """
    if type(s) is bool:
        return s
    if isinstance(s, str):
        s = s.lower()
        if s in ('y', 'yes', '1', 'true', 't', 'on'):
            return True
        if s in ('n', 'no', '0', 'false', 'f', 'off'):
            return False
    if default is None:
        raise ValueError('Use 0/1/yes/no/true/false/on/off')
    return bool(default)


def hmac(env, scope, message, hash_function=hashlib.sha256):
    """HMAC con el parámetro ``database.secret`` como clave — ≙ ``hmac``
    (``odoo19c: odoo/tools/misc.py``).

    Docstring de la fuente: *"Compute HMAC with ``database.secret`` config
    parameter as key"*. Se firma ``repr((scope, message))``: el ámbito entra
    en lo firmado, así que el mismo mensaje en dos usos da dos firmas.

    **Corregido 2026-11-03.** La versión anterior quitaba ``env`` de la firma
    y firmaba con ``SECRET_KEY`` vía ``salted_hmac``. Con ello el llamador que
    sigue la forma de la fuente —``addons/website/tools.py``,
    ``hmac(env_sudo, 'website_form_signature', value)``— pasaba el correo como
    ``hash_function`` y moría con ``InvalidAlgorithm``. Este árbol sí tiene el
    parámetro: lo siembra ``ir_config_parameter`` con un UUID.

    :param env: entorno desde el que se lee el parámetro.
    :param scope: ámbito de la firma; obligatorio y no vacío.
    :param message: lo que se autentica.
    :param hash_function: función hash del HMAC (SHA-256 por defecto).
    :return: el digest en hexadecimal.
    """
    if not scope:
        raise ValueError('Non-empty scope required')
    secret = env['ir.config_parameter'].get_param('database.secret')
    message = repr((scope, message))
    digest = hmac_lib.new(secret.encode(), message.encode(), hash_function)
    return digest.hexdigest()


# ``SKIPPED_ELEMENT_TYPES`` — nodos lxml que no son elementos "reales".
#
# Portado verbatim de la referencia (``odoo19c: odoo/tools/misc.py:117``):
# comentarios, processing-instructions y entidades, que el motor de herencia
# de vistas (``tools/template_inheritance.py``) debe saltar al recorrer los
# specs. No hay equivalente Django/stdlib: es vocabulario de lxml.
SKIPPED_ELEMENT_TYPES = (
    etree._Comment, etree._ProcessingInstruction,
    etree.CommentBase, etree.PIBase, etree._Entity,
)


def find_in_path(name):
    """≙ ``find_in_path`` (``odoo19c: odoo/tools/misc.py:130-134``).

    Resuelve un ejecutable auxiliar contra el ``PATH`` del proceso más el
    directorio extra que declare la configuración. La fuente **añade** el
    directorio al final, no lo sustituye: un binario del sistema sigue ganando,
    y la setting sólo cubre el despliegue donde el auxiliar no vive en una ruta
    estándar.

    :param name: nombre del ejecutable, sin ruta.
    :return: la ruta absoluta del primero que exista y sea ejecutable.
    :raise OSError: si ninguna entrada del camino lo tiene (contrato de
        :func:`tools.which.which`).
    """
    path = os.environ.get('PATH', os.defpath).split(os.pathsep)
    extra = config.bin_path()
    if extra and extra != 'None':
        path.append(extra)
    return which(name, path=os.pathsep.join(path))


def find_pg_tool(name):
    """≙ ``find_pg_tool`` (``odoo19c: odoo/tools/misc.py:137-144``).

    Resuelve una herramienta de PostgreSQL (``pg_dump``, ``pg_restore``) en el
    directorio que declare la configuración, o en el ``PATH`` si no hay
    ninguno.

    A diferencia de :func:`find_in_path`, la ruta configurada **sustituye** al
    ``PATH`` en vez de sumarse: cuando conviven varias versiones de PostgreSQL,
    lo que se quiere es fijar cuál corre, no dejar que gane la primera del
    camino. Esa asimetría es de la fuente y se porta tal cual.

    :param name: nombre de la herramienta.
    :return: su ruta absoluta.
    :raise Exception: si no se encuentra — la fuente convierte aquí el
        ``OSError`` de ``which`` en un error con el nombre del comando, porque
        quien lo llama informa al operador y no distingue causas de E/S.
    """
    path = None
    configurado = config.pg_path()
    if configurado and configurado != 'None':
        path = configurado
    try:
        return which(name, path=path)
    except OSError:
        raise Exception('Command `%s` not found.' % name)


def _pg_environ_for(using):
    """El entorno libpq de un alias concreto — el cuerpo de
    :func:`exec_pg_environ`, parametrizado por alias.

    La fuente tiene UNA configuración de servidor; este árbol enruta por
    empresa entre varios alias (``orm.routers``), así que respaldar una base
    concreta necesita las credenciales de SU alias. ``PGSSLMODE`` es un
    añadido propio: el despliegue habla TCP con TLS, y el socket lo ignora.
    """
    sd = connections[using].settings_dict
    env = os.environ.copy()
    host = sd.get('HOST') or None
    if host:
        env['PGHOST'] = host
    port = sd.get('PORT') or None
    if port:
        env['PGPORT'] = str(port)
    if sd.get('USER'):
        env['PGUSER'] = sd['USER']
    password = sd.get('PASSWORD') or None
    if password:
        env['PGPASSWORD'] = password
    options = sd.get('OPTIONS') or {}
    app_name = options.get('application_name')
    if app_name:
        env['PGAPPNAME'] = app_name.replace('{pid}', f'env{os.getpid()}')[:63]
    if not (host or '').startswith('/'):
        sslmode = options.get('sslmode')
        if sslmode:
            env['PGSSLMODE'] = sslmode
    return env


def exec_pg_environ():
    """≙ ``exec_pg_environ`` (``odoo19c: odoo/tools/misc.py:163-185``).

    Fuerza las variables de entorno de PostgreSQL a la configuración de la
    base, para un subproceso (``pg_dump``, ``pg_restore``, ``psql``).

    La configuración de la fuente es ``config['db_*']``; aquí la misma
    información vive en el alias por defecto de Django, y
    ``config['db_app_name']`` es su ``OPTIONS['application_name']``.
    """
    return _pg_environ_for(DEFAULT_DB_ALIAS)


def scan_languages() -> list[tuple[str, str]]:
    """≙ ``scan_languages`` (``odoo19c: odoo/tools/misc.py:453-474``).

    Todos los idiomas que la plataforma conoce, como pares
    ``(code, name)`` ordenados por nombre.

    Divergencia de mecanismo: la fuente lee ``base/data/res.lang.csv``; aquí
    ese catálogo ya es un modelo sembrado con sus 93 filas
    (``addons.base.data.res_lang_data``), activas o no, así que se consulta el
    modelo. Si no se puede leer, el desenlace es el de la fuente: se registra
    el error y queda ``en_US``.
    """
    try:
        lang_model = apps.get_model('base', 'ResLang')
        result = list(lang_model.objects.values_list('code', 'name'))
    except Exception:
        _logger.error("Could not read res.lang.csv")
        result = []

    return sorted(result or [('en_US', 'English')], key=itemgetter(1))


def _addons_paths():
    """Las raíces bajo las que :func:`file_path` admite abrir.

    ≙ el ``[*odoo.addons.__path__, config.root_path]`` de la fuente
    (``odoo19c: odoo/tools/misc.py:224``). Las dos raíces de addons las declara
    ``modules.module.ADDONS_PATHS``, que es donde este árbol las fija una sola
    vez; leerlas de ahí en vez de recomponerlas evita la segunda fuente de
    verdad que ``calibration-verified-numbers.md`` prohíbe. La tercera es
    ``config.root_path()`` — allá el paquete ``odoo/``, aquí ``src/``, la misma
    relación que ``tools.config.root_path`` ya declara.

    ``modules/module.py`` importa a su vez ``tools.misc``, porque
    ``Manifest`` abre su manifiesto con :func:`file_open`, como en la fuente.
    Los dos lados importan el **módulo** y leen el atributo al llamar
    (``modules.module.ADDONS_PATHS``, ``tools.misc.file_open``), que es la
    forma de la fuente (``import odoo.tools as tools``). Así el ciclo se
    resuelve en cualquier orden de importación
    (``designs/modules-manifest-class.md``).
    """
    return ([str(path) for path in modules.module.ADDONS_PATHS]
            + [config.root_path()])


def _file_open_tmp_paths(env):
    """Las raíces temporales registradas en la transacción de ``env``.

    ≙ ``env.transaction._Transaction__file_open_tmp_paths``
    (``odoo19c: odoo/tools/misc.py:225`` y ``:311``).

    DIVERGENCIA DE MECANISMO, no de contrato: la fuente cuelga la lista de su
    objeto ``Transaction``, que este ORM no tiene —``orm/environments.py`` es
    un ``ContextVar`` sin clase ``Environment`` ni ``Transaction``—. Su
    equivalente fiel es el objeto ``connections[alias]`` de Django: es quien
    **posee la transacción** (``atomic`` opera sobre él), y es ``local`` al
    hilo, así que la raíz temporal no se filtra a otra transacción en curso.
    Por eso el parámetro conserva el nombre ``env`` de la fuente y lleva el
    alias de conexión.

    La lista se crea al primer uso: una conexión que nunca instaló un módulo
    desde un zip no tiene por qué llevar el atributo.
    """
    connection = connections[env]
    try:
        return connection._file_open_tmp_paths
    except AttributeError:
        paths = []
        connection._file_open_tmp_paths = paths
        return paths


def file_path(file_path, filter_ext=('',), env=None, *, check_exists=True):
    """≙ ``file_path`` (``odoo19c: odoo/tools/misc.py:196-250``).

    «Verify that a file exists under a known ``addons_path`` directory and
    return its full path.»

    Es una **guarda de confinamiento**, no una comodidad: el cargador de datos
    abre rutas que vienen del manifiesto de un addon, y sin ella un
    ``'../../etc/passwd'`` saldría del árbol. La comprobación es la de la
    fuente: se normaliza la ruta, se compone contra cada raíz, y **sólo se
    acepta si el resultado sigue empezando por esa raíz** — que es lo que
    ``..`` no puede burlar después de ``normpath``.

    Dos conjuntos de raíces, como en la fuente, y el primero **excluye** al
    segundo:

    - Si la ruta es relativa y su primera componente nombra un addon **ya
      importado**, las raíces son las de ese addon y ninguna más. Dos árboles
      con un addon homónimo no se pisan: gana el que el proceso cargó, y una
      raíz temporal no puede suplantarlo.
    - Si no, son las raíces fijas más las temporales que
      :func:`file_open_temporary_directory` haya registrado en ``env``.

    :param file_path: ruta absoluta, o relativa a cualquier raíz de addons.
    :param filter_ext: extensiones admitidas (minúscula, con punto).
    :param env: alias de conexión cuya transacción puede tener raíces
        temporales; sin él, no se consultan (ver :func:`_file_open_tmp_paths`).
    :param check_exists: comprobar que el archivo existe (por defecto sí).
    :raise FileNotFoundError: si no está bajo ninguna raíz conocida.
    :raise ValueError: si su extensión no está en ``filter_ext``.
    """
    is_abs = os.path.isabs(file_path)
    normalized_path = os.path.normpath(os.path.normcase(file_path))

    if filter_ext and not normalized_path.lower().endswith(filter_ext):
        raise ValueError('Unsupported file: ' + file_path)

    # ignore leading 'addons/' if present, it's the final component of
    # root_path, but may sometimes be included in relative paths
    normalized_path = normalized_path.removeprefix('addons' + os.sep)
    file_path_split = normalized_path.split(os.path.sep)

    addon_module = f'addons.{file_path_split[0]}'
    if not is_abs and (module := sys.modules.get(addon_module)):
        addons_paths = list(map(os.path.dirname, module.__path__))
    else:
        temporary_paths = _file_open_tmp_paths(env) if env else []
        addons_paths = [*_addons_paths(), *temporary_paths]

    for addons_dir in addons_paths:
        # final path sep required to avoid partial match
        parent_path = os.path.normpath(os.path.normcase(addons_dir)) + os.sep
        if is_abs:
            candidate = normalized_path
        else:
            candidate = os.path.normpath(
                os.path.join(parent_path, normalized_path))
        if candidate.startswith(parent_path) and (
            # we check existence when asked or we have multiple paths to check
            # (there is one possibility for absolute paths)
            (not check_exists and (is_abs or len(addons_paths) == 1))
            or os.path.exists(candidate)
        ):
            return candidate

    raise FileNotFoundError('File not found: ' + file_path)


def file_open(name, mode='r', filter_ext=(), env=None):
    """≙ ``file_open`` (``odoo19c: odoo/tools/misc.py:253-286``).

    «Open a file from within the ``addons_path`` directories, as an absolute or
    relative path.»

    Abre **sólo** lo que :func:`file_path` acepta, así que hereda su
    confinamiento —``env`` incluido: sin él, una raíz temporal registrada no se
    consulta—. Las dos precauciones de la fuente se portan enteras:

    - En modo texto fuerza ``utf-8``, con su motivo verbatim: *"system locale
      could affect default encoding, even with the latest Python 3 versions"*.
    - En modo de escritura **rechaza crear archivos nuevos** (*"Don't let
      create new files"*): un cargador que puede escribir donde ya hay algo es
      una cosa; uno que puede sembrar archivos nuevos bajo el árbol de addons
      es otra.
    """
    path = file_path(name, filter_ext=filter_ext, env=env, check_exists=False)
    encoding = None
    if 'b' not in mode:
        # Force encoding for text mode, as system locale could affect default
        # encoding, even with the latest Python 3 versions.
        encoding = 'utf-8'
    if any(m in mode for m in ('w', 'x', 'a')) and not os.path.isfile(path):
        # Don't let create new files
        raise FileNotFoundError(f'Not a file: {path}')
    return open(path, mode, encoding=encoding)


@contextmanager
def file_open_temporary_directory(env):
    """≙ ``file_open_temporary_directory`` (``odoo19c:
    odoo/tools/misc.py:305-313``).

    «Create and return a temporary directory added to the directories
    ``file_open`` is allowed to read from.»

    Sirve a la instalación de un módulo desde un zip subido: lo que se acaba de
    extraer tiene que ser legible por ``file_open`` **sin** abrir el árbol
    entero ni por más tiempo del que dure la operación. De ahí la forma exacta
    de la fuente, que se porta verbatim:

    - el directorio lo crea y lo borra ``tempfile.TemporaryDirectory``;
    - el registro se retira en un ``finally``, así que una excepción en el
      cuerpo no deja la raíz abierta para el resto del proceso — el fallo
      silencioso que este ``finally`` existe para impedir.

    :param env: alias de conexión cuya transacción registra la raíz.
    :return: la ruta del directorio temporal.
    """
    with tempfile.TemporaryDirectory() as module_dir:
        paths = _file_open_tmp_paths(env)
        try:
            paths.append(module_dir)
            yield module_dir
        finally:
            paths.remove(module_dir)


# ``html_escape`` — escape HTML para mensajes construidos a mano.
#
# La referencia lo define como alias de ``markupsafe.escape``
# (``odoo19c: odoo/tools/misc.py:1305``). Aquí lo resuelve Django
# (``django.utils.html.escape``): mismo contrato para el único consumidor
# actual (mensajes de error del motor de herencia), sin añadir ``markupsafe``
# como dependencia — el criterio de este archivo: stdlib/Django antes que una
# dependencia nueva, con la decisión anotada.
html_escape = django_html_escape


def partition(
    pred: Callable[[T], bool], elems: Iterable[T],
) -> tuple[list[T], list[T]]:
    """≙ ``partition`` (``odoo19c: odoo/tools/misc.py:373``).

    Docstring de la fuente, verbatim: *"Return a pair equivalent to:
    ``filter(pred, elems), filter(lambda x: not pred(x), elems)``"*.

    Se porta —en vez de escribir las dos comprensiones donde haga falta—
    porque recorre el iterable **una sola vez**: el predicado se evalúa una vez
    por elemento, no dos. Su primer consumidor aquí son las fusiones n-arias de
    ``orm/domains.py``, que reparten las condiciones de un bloque entre las que
    llevan un subdominio y las que no.
    """
    yes: list[T] = []
    nos: list[T] = []
    for elem in elems:
        (yes if pred(elem) else nos).append(elem)
    return yes, nos


def split_every(n, iterable, piece_maker=tuple):
    """≙ ``split_every`` (``odoo19c: odoo/tools/misc.py:684-697``).

    «Splits an iterable into length-n pieces. The last piece will be shorter if
    ``n`` does not evenly divide the iterable length.»

    Se porta en vez de resolverse con Django o stdlib porque **ninguno de los
    dos lo trae**: ``itertools.batched`` existe desde Python 3.12 y sería el
    candidato, pero fija ``piece_maker=tuple`` y la referencia lo declara
    parametrizable —``odoo19c: addons/stock/models/stock_rule.py:710`` lo llama
    con el default, pero el árbol lo usa con ``list`` y con ``set`` en otros
    sitios—. Portar la firma entera cuesta ocho líneas y evita que el primer
    consumidor con otro ``piece_maker`` tenga que reintroducirlo.

    Las tres sobrecargas de ``typing.overload`` de la fuente (``:669-681``) no
    se portan: son anotación para el verificador de tipos, no conducta.

    :param n: tamaño máximo de cada trozo.
    :param iterable: iterable a trocear.
    :param piece_maker: invocable que recoge cada trozo de su rebanada; **debe
        consumir la rebanada entera**.
    """
    iterator = iter(iterable)
    piece = piece_maker(islice(iterator, n))
    while piece:
        yield piece
        piece = piece_maker(islice(iterator, n))


def discardattr(obj: object, key: str) -> None:
    """≙ ``discardattr`` (``odoo19c: odoo/tools/misc.py:700-705``).

    «Perform a ``delattr(obj, key)`` but without crashing if ``key`` is not
    present.»

    Su valor no es ahorrar tres líneas: es que quien retira un atributo **no
    tiene que saber si lo puso él**. ``pop_field`` lo llama sobre un nombre que
    puede venir de una definición de clase —y entonces el descriptor existe— o
    de un campo colgado en caliente que ya se retiró; las dos rutas terminan
    igual y ninguna necesita preguntar antes.
    """
    try:
        delattr(obj, key)
    except AttributeError:
        # silent OK because la ausencia ES el caso previsto: el contrato de la
        # fuente dice literalmente "without crashing if key is not present".
        pass


def is_list_of(values, type_):
    """≙ ``is_list_of`` (``odoo19c: odoo/tools/misc.py:1924-1930``).

    «Return True if the given values is a list / tuple of the given type.»

    Se porta en vez de escribirse en línea porque es el guardián de forma de
    ``Properties._list_to_dict``: distingue *"una lista de definiciones"* de
    cualquier otra cosa que llegue del cargador, y ese predicado se cita en el
    mensaje de error.
    """
    return isinstance(values, (list, tuple)) and all(
        isinstance(item, type_) for item in values)


def has_list_types(values, types):
    """≙ ``has_list_types`` (``odoo19c: odoo/tools/misc.py:1933-1943``).

    «Return True if the given values have the same types as the one given in
    argument, in the same order.»

    Es lo que deja a ``_remove_display_name`` distinguir un ``many2one`` ya
    reducido (``35``) de la pareja que manda el cliente (``(35, 'Bob')``) sin
    adivinar por longitud.
    """
    return (
        isinstance(values, (list, tuple)) and len(values) == len(types)
        and all(starmap(isinstance, zip(values, types)))
    )


def freehash(arg: typing.Any) -> int:
    """≙ ``freehash`` (``odoo19c: odoo/tools/misc.py:940-949``).

    Hash de cualquier objeto, incluidos los que no lo admiten. El nombre lo
    dice: *hash libre* de la exigencia de que el argumento sea hashable.

    La cascada de la fuente, verbatim: primero ``hash`` normal; si lanza, un
    ``Mapping`` se congela en un :class:`frozendict` y se hashea; un
    ``Iterable`` se hashea por el ``frozenset`` de los hashes libres de sus
    elementos; y lo que no es ninguna de las dos cae en ``id(arg)``.

    Esa última rama es la que hace que la función **nunca** lance, y también
    la que la vuelve inconsistente entre procesos: dos objetos iguales pero
    distintos dan hashes distintos. Es intencional — su único consumidor es
    :meth:`frozendict.__hash__`, que necesita un entero por valor para poder
    ser clave, no una identidad estable en disco.

    ``functools.reduce`` y ``hash`` del stdlib no lo resuelven: el stdlib
    lanza ``TypeError`` ante una lista o un dict, que es precisamente el caso
    que esta función existe para cubrir.

    :param arg: cualquier objeto, hashable o no.
    :returns: un entero; ``id(arg)`` cuando no hay otra forma de derivarlo.
    """
    try:
        return hash(arg)
    except Exception:
        if isinstance(arg, Mapping):
            return hash(frozendict(arg))
        elif isinstance(arg, Iterable):
            return hash(frozenset(freehash(item) for item in arg))
        else:
            return id(arg)


def clean_context(context: dict) -> dict:
    """≙ ``clean_context`` (``odoo19c: odoo/tools/misc.py:952-956``).

    «This function take a dictionary and remove each entry with its key
    starting with ``default_``.»

    Se porta en vez de resolverse con stdlib porque lo que se elimina no es un
    detalle de forma: las claves ``default_*`` son las que su ORM consume para
    prefijar valores al **crear** un registro. Propagarlas a una operación que
    crea otra cosa —el caso de ``StockScrap.do_replenish``, que dispara un
    abastecimiento— sembraría el registro nuevo con los defaults del formulario
    que lo originó. La referencia limpia el contexto ahí por esa razón exacta
    (``odoo19c: addons/stock/models/stock_scrap.py:171``).

    :param context: diccionario de contexto a limpiar.
    :returns: copia sin las claves ``default_*``.
    """
    return {k: v for k, v in context.items() if not k.startswith('default_')}


class frozendict(dict[K, T], typing.Generic[K, T]):
    """Diccionario inmutable y **hashable** — ≙ ``frozendict``
    (``misc.py:959-985``).

    Hereda de ``dict`` y anula los siete mutadores con
    ``NotImplementedError``. Su contraparte estricta es
    :class:`ReadonlyDict`, y la frontera entre las dos ya está declarada en el
    docstring de aquélla: ``frozendict`` cede ante ``dict.update(d, ...)``
    —que salta el método de instancia y llega al de ``dict``— y a cambio
    ``json.dumps`` lo serializa de serie, porque para el codificador es un
    ``dict``.

    Lo que ``ReadonlyDict`` **no** tiene y aquí es el motivo del porte:
    ``__hash__``. Un ``frozendict`` sirve de clave, y ése es su consumidor —
    ``Transaction.field_cache_memo`` en ``orm.environments`` indexa por el
    contexto del campo, que es un mapa.

    ``types.MappingProxyType`` tampoco lo sustituye, por la misma razón que
    en :class:`ReadonlyDict`: es una vista sobre el original, no una copia, y
    además no es hashable.

    :param K: tipo de la clave.
    :param T: tipo del valor.
    """
    __slots__ = ()

    def __delitem__(self, key):
        raise NotImplementedError("'__delitem__' not supported on frozendict")

    def __setitem__(self, key, val):
        raise NotImplementedError("'__setitem__' not supported on frozendict")

    def clear(self):
        raise NotImplementedError("'clear' not supported on frozendict")

    def pop(self, key, default=None):
        raise NotImplementedError("'pop' not supported on frozendict")

    def popitem(self):
        raise NotImplementedError("'popitem' not supported on frozendict")

    def setdefault(self, key, default=None):
        raise NotImplementedError("'setdefault' not supported on frozendict")

    def update(self, *args, **kwargs):
        raise NotImplementedError("'update' not supported on frozendict")

    def __hash__(self) -> int:  # type: ignore[override]
        items = ((key, freehash(val)) for key, val in self.items())
        return hash(frozenset(items))


class Collector(dict):
    """Un mapa de clave a tupla — ≙ ``Collector`` (``odoo19c:
    odoo/tools/misc.py:988``).

    Docstring de la fuente, verbatim: *"A mapping from keys to tuples. This
    implements a relation, and can be seen as a space optimization for
    ``defaultdict(tuple)``"*.

    Las dos mitades del contrato, y ninguna es opcional:

    - **leer lo ausente devuelve** ``()``, **sin crear la entrada**. Por eso NO
      es un ``defaultdict``: con aquél, preguntar por un campo sin inversa lo
      añadiría al mapa, y el mapa se llenaría de entradas vacías al recorrerlo;
    - **asignar vacío borra la clave**, que es lo que mantiene la invariante
      anterior después de un ``discard``.

    La anotación de la fuente es ``Collector[K, T]``; aquí la clase hereda de
    ``dict`` a secas y los tipos viajan en el docstring, igual que en
    :class:`~orm.registry.TriggerTree` y por la misma razón.
    """

    __slots__ = ()

    def __getitem__(self, key):
        return self.get(key, ())

    def __setitem__(self, key, val):
        val = tuple(val)
        if val:
            super().__setitem__(key, val)
        else:
            super().pop(key, None)

    def add(self, key, val):
        """Suma ``val`` a la tupla de ``key``, sin repetirlo."""
        vals = self[key]
        if val not in vals:
            self[key] = vals + (val,)

    def discard_keys_and_values(self, excludes):
        """Retira lo excluido de los dos lados de la relación."""
        for key in excludes:
            self.pop(key, None)
        for key, vals in list(self.items()):
            self[key] = tuple(val for val in vals if val not in excludes)


class StackMap(MutableMapping[K, T], typing.Generic[K, T]):
    """≙ ``StackMap`` (``odoo19c: odoo/tools/misc.py:1016-1054``).

    «A stack of mappings behaving as a single mapping, and used to implement
    nested scopes. The lookups search the stack from top to bottom, and
    returns the first value found. Mutable operations modify the topmost
    mapping only.»

    Su consumidor es ``Transaction.protected`` (``orm/environments.py``): el
    conjunto de campos que un cómputo está protegiendo se apila al entrar en
    ``protecting()`` y se desapila al salir, y la lectura tiene que ver el
    tope y, si no está ahí, lo de abajo. Un ``dict`` llano no lo expresa
    —perdería lo de abajo al asignar— y un ``ChainMap`` de la biblioteca
    estándar busca en el orden **inverso** al de la fuente: el suyo consulta
    el primer mapa primero, y aquí el que manda es el último apilado.
    """
    __slots__ = ['_maps']

    def __init__(self, m: MutableMapping[K, T] | None = None):
        self._maps = [] if m is None else [m]

    def __getitem__(self, key: K) -> T:
        for mapping in reversed(self._maps):
            if key in mapping:
                return mapping[key]
        raise KeyError(key)

    def __setitem__(self, key: K, val: T):
        self._maps[-1][key] = val

    def __delitem__(self, key: K):
        del self._maps[-1][key]

    def __iter__(self) -> Iterator[K]:
        return iter({key for mapping in self._maps for key in mapping})

    def __len__(self) -> int:
        return sum(1 for key in self)

    def __str__(self) -> str:
        return f"<StackMap {self._maps}>"

    def pushmap(self, m: MutableMapping[K, T] | None = None):
        """Apila un mapa nuevo — el que recibirá las escrituras."""
        self._maps.append({} if m is None else m)

    def popmap(self) -> MutableMapping[K, T]:
        """Desapila el mapa del tope y lo devuelve."""
        return self._maps.pop()


class OrderedSet(MutableSet[T], typing.Generic[T]):
    """≙ ``OrderedSet`` (``odoo19c: odoo/tools/misc.py:1057-1096``).

    «A set collection that remembers the elements first insertion order.»

    Se porta en vez de resolverse con stdlib porque **no hay sustituto**: un
    `set` de Python no promete orden, y un `dict` con valores `None` da el
    orden pero no la interfaz de conjunto (`|`, `&`, `-`, `add`, `discard`)
    que la referencia usa. `MutableSet` de `collections.abc` deriva los
    operadores de los tres métodos abstractos, así que la implementación es
    la de la fuente y el resto lo pone la ABC — igual que allá.

    El orden importa donde se usa: ``_action_assign`` acumula los movimientos
    asignados en uno de éstos y luego los escribe en bloque; con un `set` el
    orden de escritura cambiaría entre ejecuciones y con él el orden de los
    quants tocados.
    """

    __slots__ = ['_map']

    def __init__(self, elems: Iterable[T] = ()):
        self._map: dict[T, None] = dict.fromkeys(elems)

    def __contains__(self, elem):
        return elem in self._map

    def __iter__(self):
        return iter(self._map)

    def __len__(self):
        return len(self._map)

    def add(self, elem):
        self._map[elem] = None

    def discard(self, elem):
        self._map.pop(elem, None)

    def update(self, elems):
        self._map.update(zip(elems, repeat(None)))

    def difference_update(self, elems):
        for elem in elems:
            self.discard(elem)

    def __repr__(self):
        return f'{type(self).__name__}({list(self)!r})'

    def intersection(self, *others):
        return reduce(OrderedSet.__and__, others, self)

    def copy(self):
        new_set = OrderedSet()
        new_set._map = self._map.copy()      # copia atómica del dict
        return new_set


class LastOrderedSet(OrderedSet[T], typing.Generic[T]):
    """≙ ``LastOrderedSet`` (``odoo19c: odoo/tools/misc.py:1098-1108``).

    «A set collection that remembers the elements last insertion order.»

    Entra con ``OrderedSet`` porque es su única diferencia —re-insertar mueve
    el elemento al final— y portarlo aparte dejaría el par incompleto.
    """

    def add(self, elem):
        self.discard(elem)
        super().add(elem)

    def copy(self):
        # ≙ ``:1104-1107``: la copia conserva el tipo, y con él la regla de
        # que re-insertar mueve el elemento al final.
        new_set = LastOrderedSet()
        new_set._map = self._map.copy()      # copia atómica del dict
        return new_set


def groupby(iterable: Iterable[T], key: Callable[[T], K] = lambda arg: arg):
    """≙ ``groupby`` (``odoo19c: odoo/tools/misc.py:1201-1210``).

    «Return a collection of pairs ``(key, elements)`` from ``iterable``. The
    ``key`` is a function computing a key value for each element. This
    function is similar to ``itertools.groupby``, but aggregates all elements
    under the same key, not only consecutive elements.»

    La última frase es la razón de portarlo: ``itertools.groupby`` **corta al
    cambiar la clave**, así que sobre una lista sin ordenar devuelve el mismo
    grupo varias veces. Sustituirlo por el del stdlib exigiría ordenar antes
    por la clave — y las claves de sus consumidores son tuplas de registros
    (ubicación, lote, paquete, dueño), que no tienen orden natural.
    """
    groups = defaultdict(list)
    for elem in iterable:
        groups[key(elem)].append(elem)
    return groups.items()


def unique(it: Iterable[T]) -> Iterator[T]:
    """≙ ``unique`` (``odoo19c: odoo/tools/misc.py:1213-1224``).

    «"Uniquifier" for the provided iterable: will output each element of the
    iterable once.» Los elementos deben ser hashables.

    Se porta en vez de resolverlo con ``dict.fromkeys`` porque los dos
    difieren en lo que importa a su consumidor: ``unique`` es un **generador
    perezoso** —emite el primer elemento sin haber recorrido el resto— y
    ``list(dict.fromkeys(it))`` materializa la secuencia entera antes de
    devolver nada. ``_RelationalMulti._update_cache`` lo consume mientras
    drena los parches pendientes de la transacción, así que la pereza no es
    cosmética: la lista intermedia se construiría en cada escritura.
    """
    seen = set()
    for e in it:
        if e not in seen:
            seen.add(e)
            yield e


def named_to_positional_printf(string, args):
    """≙ ``named_to_positional_printf`` (``odoo19c: odoo/tools/misc.py:1959``).

    Convierte una plantilla printf con argumentos por nombre
    (``"%(x)s"``) en su equivalente posicional (``"%s"``) con la tupla de
    valores en el orden en que la plantilla los consume. Su consumidor es
    ``tools.sql.SQL``, que la importa igual que la referencia
    (``odoo19c: odoo/tools/sql.py:20``).
    """
    pargs = _PrintfArgs(args)
    return string.replace('%%', '%%%%') % pargs, tuple(pargs.values)


class _PrintfArgs:
    """≙ ``_PrintfArgs`` (``odoo19c: odoo/tools/misc.py:1967``).

    Objeto ayudante: al formatear con ``%``, cada ``%(clave)s`` que la
    plantilla consume registra su valor en orden y se sustituye por ``%s``.
    """
    __slots__ = ('mapping', 'values')

    def __init__(self, mapping):
        self.mapping = mapping
        self.values = []

    def __getitem__(self, key):
        self.values.append(self.mapping[key])
        return "%s"


#: ≙ ``ADDRESS_REGEX`` (``odoo19c: odoo/tools/misc.py:1913``), verbatim.
#:
#: Tres grupos: el nombre de la calle (no codicioso), un número que empieza por
#: dígito, y un segundo número tras un `` - ``. El ``re.DOTALL`` es de la
#: fuente y no es cosmético: una calle capturada de un formulario puede traer
#: un salto de línea, y sin él el ``.`` no lo cruza y el número se pierde.
ADDRESS_REGEX = re.compile(r'^(.*?)(\s[0-9][0-9\S]*)?(?: - (.+))?$',
                           flags=re.DOTALL)


def street_split(street):
    """≙ ``street_split`` (``odoo19c: odoo/tools/misc.py:1914-1921``),
    verbatim.

    Parte una calle en sus tres piezas. La fuente la consume en
    ``ResPartner._get_street_split`` y la reusan siete addons más —los de
    localización de facturación electrónica (``l10n_ch``, ``l10n_dk_oioubl``)
    y ``payment_adyen``—, que necesitan el número por separado porque el
    formato de intercambio lo pide en su propio campo.

    Devuelve siempre las tres claves; las ausentes son cadena vacía, nunca
    ``None`` — ``match.groups('')`` fija ese valor por defecto.
    """
    match = ADDRESS_REGEX.match(street or '')
    results = match.groups('') if match else ('', '', '')
    return {
        'street_name': results[0].strip(),
        'street_number': results[1].strip(),
        'street_number2': results[2],
    }


def babel_locale_parse(lang_code):
    """≙ ``babel_locale_parse`` (``odoo19c: odoo/tools/misc.py:1329-1338``).

    El ``babel.Locale`` de un código de idioma, con la cadena de respaldo de la
    fuente: el código pedido, luego el del entorno, y ``en_US`` como último
    recurso. Los dos ``except`` son deliberadamente anchos porque babel lanza
    familias distintas —``ValueError`` por un código mal formado,
    ``UnknownLocaleError`` por uno bien formado que no existe— y en ninguno de
    los dos casos hay nada que decidir: se pasa al siguiente respaldo.

    Nunca lanza: quien lo llama formatea un valor para mostrarlo, y un idioma
    desconocido no puede tumbar la respuesta.

    :param lang_code: código de idioma, o ``None``.
    :return: el ``babel.Locale`` resuelto.
    """
    if lang_code:
        try:
            return babel.Locale.parse(lang_code)
        except Exception:
            # silent OK because el codigo pedido no resuelve y el contrato de
            # la fuente es pasar al siguiente respaldo, no propagar el error.
            pass
    try:
        return babel.Locale.default()
    except Exception:
        return babel.Locale.parse('en_US')


def parse_date(value, lang_code=None):
    """≙ ``parse_date`` (``odoo19c: odoo/tools/misc.py:1455-1472``).

    Convierte la fecha que un usuario **teclea** al ``date`` que el ORM
    entiende, y **devuelve la cadena original si no parsea** — que es el
    contrato de la fuente, no un descuido: quien busca «BBVA» en un campo de
    fecha tiene que llegar al buscador de texto, no a un error.

    La fuente usa ``babel.dates.parse_date`` con el *locale* de
    ``res.lang``. Aquí el mecanismo nativo es
    ``django.utils.formats.get_format('DATE_INPUT_FORMATS')``, que es la MISMA
    capacidad por la vía del stack: la lista de formatos de entrada de la
    localización activa. Medido con ``LANGUAGE_CODE = 'es-mx'``:
    ``['%d/%m/%Y', '%d/%m/%y', '%Y%m%d', '%Y-%m-%d']`` — el día antes del mes,
    que es lo que distingue una localización de otra y lo único que babel
    aportaría.

    **Corregido 2026-09-03.** Este párrafo decía *"no se añade ``babel`` como
    dependencia: medido, no está instalado"*, y eso dejó de ser cierto:
    ``babel>=2.14.0`` está declarado en ``pyproject.toml:67`` y resuelve a
    2.18.0 bajo ``uv run``. La divergencia de mecanismo sigue en pie —se usa la
    lista de formatos de Django, no ``babel.dates.parse_date``— pero su razón
    ya
    no es la ausencia de la librería, sino que el formato de entrada del
    usuario
    lo gobierna la localización activa de Django. Re-decidir el mecanismo con
    babel presente es la tarea **#360**.

    :param value: la cadena tecleada.
    :param lang_code: código de idioma; ``None`` usa el activo.
    :return: ``datetime.date`` si alguno de los formatos casa; si no, ``value``
        sin tocar.
    """
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value
    if not isinstance(value, str):
        return value
    for formato in django_formats.get_format('DATE_INPUT_FORMATS',
                                             lang=lang_code):
        try:
            return datetime.datetime.strptime(value, formato).date()
        except (ValueError, TypeError):
            continue
    return value


def get_lang(env, lang_code=None):
    """≙ ``get_lang`` (``odoo19c: odoo/tools/misc.py:1308-1326``).

    El primer idioma instalado entre el código pedido, el del contexto y el del
    partner de la empresa; si ninguno lo está, ``en_US`` o el primero
    instalado. Devuelve su ``LangData`` (``res.lang._get_data``).

    ``env.user.company_id.partner_id.lang`` de la fuente es ``env.company`` y
    su partner: aquí la empresa activa la fija el contexto de la petición.
    """
    res_lang = apps.get_model('base', 'ResLang')
    langs = [code for code, _ in res_lang.get_installed()]
    lang = 'en_US' if 'en_US' in langs else langs[0]
    company = env.company
    has_partner = company is not None and company.partner_id
    partner = company.partner if has_partner else None
    if lang_code and lang_code in langs:
        lang = lang_code
    elif (context_lang := env.context.get('lang')) in langs:
        lang = context_lang
    elif (company_lang := getattr(partner, 'lang', None)) in langs:
        lang = company_lang
    return res_lang._get_data(code=lang)


#: Los cuatro colores que ``get_diff`` pinta sobre la tabla de ``HtmlDiff``:
#: quitado y añadido, y su fondo de celda. El primer par es el esquema oscuro
#: y el segundo el claro, en el orden en que la fuente los declara
#: (``odoo19c: odoo/tools/misc.py:1746-1747``).
DIFF_COLORS_DARK = ('#7f2d2f', '#406a2d', '#51232f', '#3f483b')
DIFF_COLORS_LIGHT = ('#ffc1c0', '#abf2bc', '#ffebe9', '#e6ffec')

#: La hoja de estilo que la fuente inyecta cuando quien llama no trae la suya
#: (``:1748-1767``). Va como constante y no dentro de la función porque lleva
#: cuatro marcadores ``%s`` y anidarla en el cuerpo la hacía ilegible.
DIFF_DEFAULT_STYLE = """
            <style>
                .modal-dialog.modal-lg:has(table.diff) {
                    max-width: 1600px;
                    padding-left: 1.75rem;
                    padding-right: 1.75rem;
                }
                table.diff { width: 100%%; }
                table.diff th.diff_header { width: 50%%; }
                table.diff td.diff_header { white-space: nowrap; }
                table.diff td.diff_header + td { width: 50%%; }
                table.diff td { word-break: break-all; vertical-align: top; }
                table.diff .diff_chg, table.diff .diff_sub,
                table.diff .diff_add {
                    display: inline-block;
                    color: inherit;
                }
                table.diff .diff_sub,
                table.diff td:nth-child(3) > .diff_chg { background-color: %s }
                table.diff .diff_add,
                table.diff td:nth-child(6) > .diff_chg { background-color: %s }
                table.diff td:nth-child(3):has(>.diff_chg, .diff_sub) {
                    background-color: %s }
                table.diff td:nth-child(6):has(>.diff_chg, .diff_add) {
                    background-color: %s }
            </style>
        """


def get_diff(data_from, data_to, custom_style=False, dark_color_scheme=False):
    """≙ ``get_diff`` (``odoo19c: odoo/tools/misc.py:1722-1778``).

    La diferencia entre dos textos, como tabla HTML. El motor es
    ``difflib.HtmlDiff`` de la biblioteca estándar — el mismo que usa la
    fuente— con sus mismos parámetros: ``tabsize=2``, ``context=True`` (sólo
    las líneas que cambian, no el archivo entero) y ``numlines=3``.

    Lo consume ``ServerActionHistoryWizard._compute_code_diff``, que compara
    el código vigente de una acción con el de una revisión guardada.

    :param data_from: par ``(texto, encabezado)`` del lado izquierdo.
    :param data_to: par ``(texto, encabezado)`` del lado derecho.
    :param custom_style: hoja de estilo propia, con su etiqueta ``<style>``.
    :param dark_color_scheme: si el lector usa el esquema oscuro.
    :return: la tabla HTML, con su estilo adjunto.
    """
    def handle_style(html_diff, custom_style, dark_color_scheme):
        """Añade a las clases de ``HtmlDiff`` las de Bootstrap 4.

        La biblioteca marca el DOM con clases propias (``diff_header``,
        ``diff_next``); la fuente les apenda las suyas en vez de reescribir
        el generador, y aquí igual.
        """
        to_append = {
            'diff_header': 'bg-600 text-light text-center align-top px-2',
            'diff_next': 'd-none',
        }
        for old, new in to_append.items():
            html_diff = html_diff.replace(old, '%s %s' % (old, new))
        html_diff = html_diff.replace('nowrap', '')
        colors = DIFF_COLORS_DARK if dark_color_scheme else DIFF_COLORS_LIGHT
        html_diff += custom_style or DIFF_DEFAULT_STYLE % colors
        return html_diff

    diff = HtmlDiff(tabsize=2).make_table(
        data_from[0].splitlines(),
        data_to[0].splitlines(),
        data_from[1],
        data_to[1],
        context=True,  # sólo las líneas de la diferencia, no todo el código
        numlines=3,
    )
    return handle_style(diff, custom_style, dark_color_scheme)


# Los dos espacios que ``format_amount`` inserta, por su nombre Unicode.
# Como constantes y no como escape ``\N{...}`` dentro de la f-string: ahí la
# llave doble que Python exige colisiona con la sintaxis de la propia f-string.
NON_BREAKING_SPACE = '\N{NO-BREAK SPACE}'
ZERO_WIDTH_NO_BREAK_SPACE = '\ufeff'


def format_amount(env, amount, currency, lang_code=None, trailing_zeroes=True):
    """≙ ``format_amount`` (``odoo19c: odoo/tools/misc.py:1635-1651``).

    El importe con su símbolo, redondeado a los decimales de la moneda,
    agrupado según la localización y con el símbolo del lado que la moneda
    declara.

    Los dos reemplazos de espacio **no son cosmética**: el espacio duro impide
    que un salto de línea separe la cifra de su símbolo, y el
    ``ZERO WIDTH NO-BREAK SPACE`` tras el signo menos impide que un guion al
    final de línea se lea como partición de palabra. Se portan verbatim.

    :param env: el entorno del que se resuelve el idioma.
    :param amount: el importe.
    :param currency: el ``ResCurrency`` que fija redondeo, símbolo y posición.
    :param lang_code: idioma a usar; ``None`` resuelve con ``get_lang``.
    :param trailing_zeroes: si se conservan los ceros finales.
    :return: la cadena formateada.
    """
    fmt = f'%.{currency.decimal_places}f'
    res_lang = apps.get_model('base', 'ResLang')
    lang = res_lang.objects.get(pk=get_lang(env, lang_code).id)
    formatted = lang.format(fmt, currency.round(amount), grouping=True)
    decimal_point = lang.decimal_point

    formatted = (formatted.replace(' ', NON_BREAKING_SPACE)
                 .replace('-', '-' + ZERO_WIDTH_NO_BREAK_SPACE))

    if not trailing_zeroes:
        formatted = re.sub(rf'{re.escape(decimal_point)}?0+$', '', formatted)

    symbol = currency.symbol or ''
    if currency.position == 'before':
        return symbol + NON_BREAKING_SPACE + formatted
    return formatted + NON_BREAKING_SPACE + symbol


#: ≙ ``odoo.fields.Datetime``. La fuente lo importa DENTRO de ``format_date``,
#: ``format_datetime`` y ``format_time``, eximido de la regla PLC0415, porque
#: ``odoo.fields`` importa este módulo. Aquí el ciclo es el mismo
#: (``orm/fields_temporal.py`` importa ``tools.misc``), y la regla del árbol
#: prohíbe el import perezoso. **Divergencia de mecanismo:** se toma la clase
#: de Django que ``orm/fields_temporal.py`` adorna con ``from_string`` y
#: ``context_timestamp`` (``models.DateTimeField.from_string = …``), que ya
#: está cargada cuando cualquiera de estas funciones corre.
_Datetime = django_models.DateTimeField


def _res_lang(env, lang_code=None):
    """La fila de ``res.lang`` de :func:`get_lang` — ≙
    ``env['res.lang'].browse(get_lang(env, lang_code).id)``; aquí ``res.lang``
    es un modelo de Django y la fila se lee por su clave."""
    res_lang = apps.get_model('base', 'ResLang')
    return res_lang.objects.get(pk=get_lang(env, lang_code).id)


def _user_tz(env):
    """``env.user.tz`` de la fuente; aquí la zona vive en el partner."""
    partner = getattr(env.user, 'partner', None)
    return getattr(partner, 'tz', None)


def _as_utc(value):
    """El instante en UTC, con zona.

    **Divergencia de mecanismo**: la fuente hace ``pytz.utc.localize(value)``,
    que exige un valor ingenuo porque su almacén guarda UTC sin zona. Este
    stack declara ``USE_TZ = True`` y la columna devuelve el valor con zona;
    ``localize`` lo rechazaría. Un valor ingenuo se lee como UTC, igual que
    allá; uno con zona se convierte.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=datetime.timezone.utc)
    return value.astimezone(datetime.timezone.utc)


def _localize(value, tz):
    """``utc.astimezone(pytz.timezone(tz_name))`` con el mismo respaldo que la
    fuente: una zona inválida deja el instante en UTC."""
    utc_datetime = _as_utc(value)
    try:
        return utc_datetime.astimezone(zoneinfo.ZoneInfo(tz))
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        # silent OK because la fuente atrapa la zona inválida y formatea en UTC
        return utc_datetime


def formatLang(env, value, digits=2, grouping=True, dp=None,
               currency_obj=None, rounding_method='HALF-EVEN',
               rounding_unit='decimals'):
    """≙ ``formatLang`` (``odoo19c: odoo/tools/misc.py:1342-1409``).

    Docstring de la fuente, verbatim en lo que gobierna: *"This function will
    format a number `value` to the appropriate format of the language
    used."* ``dp`` nombra una precisión decimal y gana a ``digits`` y a la
    moneda; ``rounding_unit`` redondea a decimales, unidades, miles, lakhs o
    millones; con moneda, su símbolo va del lado que declara.
    """
    # We don't want to return 0
    if value == '':
        return ''

    if rounding_unit == 'decimals':
        if dp:
            digits = env['decimal.precision'].precision_get(dp)
        elif currency_obj:
            digits = currency_obj.decimal_places
    else:
        digits = 0

    rounding_unit_mapping = {
        'decimals': 1,
        'thousands': 10**3,
        'lakhs': 10**5,
        'millions': 10**6,
        'units': 1,
    }

    value /= rounding_unit_mapping[rounding_unit]

    rounded_value = float_round(value, precision_digits=digits,
                                rounding_method=rounding_method)
    lang = _res_lang(env)
    formatted_value = lang.format(f'%.{digits}f', rounded_value,
                                  grouping=grouping)

    if currency_obj and currency_obj.symbol:
        arguments = (formatted_value, NON_BREAKING_SPACE, currency_obj.symbol)

        return '%s%s%s' % (arguments if currency_obj.position == 'after'
                           else arguments[::-1])

    return formatted_value


def format_date(env, value, lang_code=None, date_format=False):
    """≙ ``format_date`` (``odoo19c: odoo/tools/misc.py:1412-1452``).

    La fecha en el formato dado (LDML) o en el del idioma. Una cadena más
    corta que una fecha da ``''``; una más larga es un instante y se lleva a la
    zona del contexto antes de tomar su día, como un ``datetime`` ingenuo.
    """
    if not value:
        return ''
    if isinstance(value, str):
        if len(value) < DATE_LENGTH:
            return ''
        if len(value) > DATE_LENGTH:
            # a datetime, convert to correct timezone
            value = _Datetime.from_string(value)
            value = _Datetime.context_timestamp(env['res.lang'], value)
        else:
            value = _Datetime.from_string(value)
    elif isinstance(value, datetime.datetime) and not value.tzinfo:
        # a datetime, convert to correct timezone
        value = _Datetime.context_timestamp(env['res.lang'], value)

    lang = get_lang(env, lang_code)
    locale = babel_locale_parse(lang.code)
    if not date_format:
        date_format = posix_to_ldml(lang.date_format, locale=locale)

    assert isinstance(value, datetime.date)  # datetime is a subclass of date
    return babel.dates.format_date(value, format=date_format, locale=locale)


def format_datetime(env, value, tz=False, dt_format='medium', lang_code=None):
    """≙ ``format_datetime`` (``odoo19c: odoo/tools/misc.py:1475-1523``).

    Docstring de la fuente: *"Formats the datetime in a given format"*;
    ``dt_format`` es ``'medium'``, ``'short'`` (sin segundos) o un patrón de
    babel, y la zona es ``tz``, la del usuario o UTC.
    """
    if not value:
        return ''
    if isinstance(value, str):
        timestamp = _Datetime.from_string(value)
    else:
        timestamp = value

    tz_name = tz or _user_tz(env) or 'UTC'
    localized_datetime = _localize(timestamp, tz_name)

    lang = get_lang(env, lang_code)

    # lang can be inactive, so `lang` is empty
    locale = babel_locale_parse(lang.code or lang_code)
    if not dt_format or dt_format == 'medium':
        date_format = posix_to_ldml(lang.date_format, locale=locale)
        time_format = posix_to_ldml(lang.time_format, locale=locale)
        dt_format = '%s %s' % (date_format, time_format)
    elif dt_format == 'short':
        date_format = posix_to_ldml(lang.date_format, locale=locale)
        time_format = posix_to_ldml(lang.time_format.replace(':%S', ''),
                                    locale=locale)
        dt_format = '%s %s' % (date_format, time_format)

    # Babel allows to format datetime in a specific language without change
    # locale. So month 1 = January in English, and janvier in French.
    # Formatting available here:
    # http://babel.pocoo.org/en/latest/dates.html#date-fields
    return babel.dates.format_datetime(localized_datetime, dt_format,
                                       locale=locale)


def format_time(env, value, tz=False, time_format='medium', lang_code=None):
    """≙ ``format_time`` (``odoo19c: odoo/tools/misc.py:1526-1570``).

    Docstring de la fuente: *"Format the given time (hour, minute and
    second) with the current user preference (language, format, ...)"*. Un
    ``time`` se formatea tal cual; un instante, en la zona dada o la del
    usuario.
    """
    if not value:
        return ''

    if isinstance(value, datetime.time):
        localized_time = value
    else:
        if isinstance(value, str):
            value = _Datetime.from_string(value)
        assert isinstance(value, datetime.datetime)
        tz_name = tz or _user_tz(env) or 'UTC'
        localized_time = _localize(value, tz_name).timetz()

    lang = get_lang(env, lang_code)
    locale = babel_locale_parse(lang.code)
    if not time_format or time_format == 'medium':
        time_format = posix_to_ldml(lang.time_format, locale=locale)
    elif time_format == 'short':
        time_format = posix_to_ldml(lang.time_format.replace(':%S', ''),
                                    locale=locale)

    return babel.dates.format_time(localized_time, format=time_format,
                                   locale=locale)


def _format_time_ago(env, time_delta, lang_code=None, add_direction=True):
    """≙ ``_format_time_ago`` (``odoo19c: odoo/tools/misc.py:1573-1587``):
    el intervalo en palabras del idioma del contexto, de la empresa del
    usuario o del primero instalado."""
    if not lang_code:
        res_lang = apps.get_model('base', 'ResLang')
        langs = [code for code, _ in res_lang.get_installed()]
        if (ctx_lang := env.context.get('lang')) in langs:
            lang_code = ctx_lang
        else:
            company = getattr(env.user, 'company', None)
            partner = getattr(company, 'partner', None)
            lang_code = getattr(partner, 'lang', None) or langs[0]
        assert isinstance(lang_code, str)
    locale = babel_locale_parse(lang_code)
    return babel.dates.format_timedelta(-time_delta,
                                        add_direction=add_direction,
                                        locale=locale)


def format_decimalized_number(number, decimal=1):
    """Format a number to display to nearest metrics unit next to it.

    Do not display digits if all visible digits are null.
    Do not display units higher then "Tera" because most people don't know
    what a "Yotta" is. — ≙ ``odoo19c: odoo/tools/misc.py:1590-1612``.

    ::

        >>> format_decimalized_number(123_456.789)
        123.5k
        >>> format_decimalized_number(123_000.789)
        123k
        >>> format_decimalized_number(-123_456.789)
        -123.5k
        >>> format_decimalized_number(0.789)
        0.8
    """
    for unit in ['', 'k', 'M', 'G']:
        if abs(number) < 1000.0:
            return "%g%s" % (round(number, decimal), unit)
        number /= 1000.0
    return "%g%s" % (round(number, decimal), 'T')


def format_decimalized_amount(amount, currency=None):
    """Format an amount to display the currency and also display the metric
    unit of the amount. — ≙ ``odoo19c: odoo/tools/misc.py:1615-1632``.
    """
    formated_amount = format_decimalized_number(amount)

    if not currency:
        return formated_amount

    if currency.position == 'before':
        return "%s%s" % (currency.symbol or '', formated_amount)

    return "%s %s" % (formated_amount, currency.symbol or '')


def format_duration(value):
    """ Format a float: used to display integral or fractional values as
        human-readable time spans (e.g. 1.5 as "01:30"). — ≙
        ``odoo19c: odoo/tools/misc.py:1654-1665``.
    """
    hours, minutes = divmod(abs(value) * 60, 60)
    minutes = round(minutes)
    if minutes == 60:
        minutes = 0
        hours += 1
    if value < 0:
        return '-%02d:%02d' % (hours, minutes)
    return '%02d:%02d' % (hours, minutes)


def remove_accents(input_str: str) -> str:
    """Sustituye las latinas acentuadas por su equivalente ASCII.

    ≙ ``remove_accents`` (``odoo19c: odoo/tools/misc.py:713-720``), verbatim
    en mecanismo: descomponer en NFKD y descartar los caracteres
    combinantes. Cambia el significado del texto y sólo sirve para algunos
    casos — la fuente lo dice de sí misma, y es cierto: es la aproximación
    barata al ``unaccent`` de PostgreSQL, no su equivalente exacto.

    Su consumidor es el ``ilike`` en memoria de ``Field.filter_function``,
    que compara igual que el lookup ``sql_ilike`` pide al motor.
    """
    if not input_str:
        return input_str
    nkfd_form = unicodedata.normalize('NFKD', input_str)
    return ''.join(c for c in nkfd_form if not unicodedata.combining(c))


class unquote(str):
    """Cadena cuyo ``repr()`` sale sin comillas ni escapes — ≙ ``unquote``
    (``odoo19c: odoo/tools/misc.py:723-743``), verbatim.

    El nombre viene del ``unquote`` de Lisp. Sirve para dejar el nombre
    desnudo de una variable dentro del ``repr()`` de un dict que después se
    evalúa: sin ella, ``{'test': 'active_id'}`` fija la cadena literal; con
    ella, ``{'test': active_id}`` deja la referencia por resolver.

    Aquí lo consume ``IrActionsServer._get_children_domain``, que declara el
    dominio de las hijas con ``model_id`` e ``id`` como nombres a resolver en
    el contexto del cliente, no como valores del registro actual.

    Úsese con cuidado: ``repr()`` deja de ser reversible, que es justo lo que
    esta clase busca.

        >>> unquote('active_id')
        active_id
        >>> {'test': unquote('active_id')}
        {'test': active_id}
    """

    __slots__ = ()

    def __repr__(self):
        return self


class DotDict(dict):
    """≙ ``DotDict`` (``odoo19c: tools/misc.py:1710-1719``) — acceso por punto
    a las claves de un diccionario. ``foo = DotDict({'bar': False}); foo.bar``.
    Un valor que a su vez sea diccionario sale envuelto igual.
    """

    def __getattr__(self, attrib):
        val = self.get(attrib)
        return DotDict(val) if isinstance(val, dict) else val


# ═══════════════════════════════════════════════════════════════════════════
# Símbolos puros portados el 2026-11-03 — ``odoo19c: odoo/tools/misc.py``.
#
# La regla de la cabecera («sólo símbolos con consumidor») cede ante la
# directiva vigente del ejecutor: un contrato aplicable no se excluye porque
# aún no tenga consumidor portado. Ninguno de estos lo resuelve la biblioteca
# estándar con la misma forma; cada uno cita su tramo de la fuente.
# ═══════════════════════════════════════════════════════════════════════════


def flatten(list):
    """≙ ``flatten`` (``:319-349``), obsoleto desde 18.0 como en la fuente:
    aplana una estructura anidada; cadenas y bytes cuentan como hojas."""
    warnings.warn("deprecated since 18.0", category=DeprecationWarning,
                  stacklevel=2)
    result = []
    for element in list:
        is_leaf = isinstance(element, (bytes, str))
        if is_leaf or not isinstance(element, Iterable):
            result.append(element)
        else:
            result.extend(flatten(element))
    return result


def reverse_enumerate(lst):
    """≙ ``reverse_enumerate`` (``:352-370``): ``enumerate`` hacia atrás."""
    return zip(range(len(lst) - 1, -1, -1), reversed(lst))


def topological_sort(elems):
    """≙ ``topological_sort`` (``:383-413``): las claves de ``elems`` con sus
    dependencias antes que ellas. Una dependencia que no es clave no aparece
    en el resultado."""
    result = []
    visited = set()

    def visit(node):
        if node not in visited:
            visited.add(node)
            if node in elems:
                for dependency in elems[node]:
                    visit(dependency)
                result.append(node)

    for element in elems:
        visit(element)
    return result


def merge_sequences(*iterables):
    """≙ ``merge_sequences`` (``:416-442``): la unión de las secuencias, en el
    orden parcial que fijan, con sesgo hacia el final de la última."""
    dependencies = defaultdict(list)
    for iterable in iterables:
        previous = _NO_PREVIOUS
        for item in iterable:
            if previous is _NO_PREVIOUS:
                dependencies[item]
            else:
                dependencies[item].append(previous)
            previous = item
    return topological_sort(dependencies)


#: El centinela de :func:`merge_sequences` (``SENTINEL`` en la fuente).
_NO_PREVIOUS = object()


def get_iso_codes(lang):
    """≙ ``get_iso_codes`` (``:445-450``): ``fr_FR`` → ``fr``; ``es_MX``
    queda."""
    if lang.find('_') != -1:
        lang_items = lang.split('_')
        if lang_items[0] == lang_items[1].lower():
            lang = lang_items[0]
    return lang


def mod10r(number):
    """≙ ``mod10r`` (``:477-490``): el número con su dígito de control por
    módulo 10 recursivo (referencias bancarias suizas)."""
    codec = [0, 9, 4, 6, 8, 2, 7, 1, 3, 5]
    report = 0
    result = ""
    for digit in number:
        result += digit
        if digit.isdigit():
            report = codec[(int(digit) + report) % 10]
    return result + str((10 - report) % 10)


def human_size(sz):
    """≙ ``human_size`` (``:519-532``): el tamaño legible; ``False`` si no hay.
    Una cadena se mide por su longitud."""
    if not sz:
        return False
    units = ('bytes', 'Kb', 'Mb', 'Gb', 'Tb')
    if isinstance(sz, str):
        sz = len(sz)
    size, index = float(sz), 0
    while size >= 1024 and index < len(units) - 1:
        size /= 1024
        index += 1
    return "%0.2f %s" % (size, units[index])


#: ≙ ``POSIX_TO_LDML`` (``:588-614``), verbatim: la letra de ``strftime`` por
#: su patrón LDML. ``%c``, ``%z`` y ``%Z`` quedan fuera como en la fuente.
POSIX_TO_LDML = {
    'a': 'E',
    'A': 'EEEE',
    'b': 'MMM',
    'B': 'MMMM',
    'd': 'dd',
    '-d': 'd',
    'H': 'HH',
    'I': 'hh',
    'j': 'DDD',
    'm': 'MM',
    '-m': 'M',
    'M': 'mm',
    'p': 'a',
    'S': 'ss',
    'U': 'w',
    'w': 'e',
    'W': 'w',
    'y': 'yy',
    'Y': 'yyyy',
}


def posix_to_ldml(fmt, locale):
    """≙ ``posix_to_ldml`` (``:616-666``): un patrón ``strftime`` como patrón
    de fecha LDML. Las letras sueltas van entre comillas porque LDML usa
    letras; ``%x``/``%X`` toman los formatos corto y medio del ``locale``."""
    buf = []
    pc = False
    minus = False
    quoted = []
    for char in fmt:
        if not pc and char.isalpha():
            quoted.append(char if char != "'" else "''")
            continue
        if quoted:
            buf.append("'")
            buf.append(''.join(quoted))
            buf.append("'")
            quoted = []
        if pc:
            if char == '%':
                buf.append('%')
            elif char == 'x':
                buf.append(locale.date_formats['short'].pattern)
            elif char == 'X':
                buf.append(locale.time_formats['medium'].pattern)
            elif char == '-':
                minus = True
                continue
            else:
                if minus:
                    char = '-' + char
                    minus = False
                buf.append(POSIX_TO_LDML[char])
            pc = False
        elif char == '%':
            pc = True
        else:
            buf.append(char)
    if quoted:
        buf.append("'")
        buf.append(''.join(quoted))
        buf.append("'")
    return ''.join(buf)


class mute_logger(logging.Handler):
    """≙ ``mute_logger`` (``:746-783``): silencia los loggers dados mientras
    dura el bloque, como gestor de contexto o como decorador."""

    def __init__(self, *loggers):
        super().__init__()
        self.loggers = loggers
        self.old_params = {}

    def __enter__(self):
        for logger_name in self.loggers:
            logger = logging.getLogger(logger_name)
            self.old_params[logger_name] = (logger.handlers, logger.propagate)
            logger.propagate = False
            logger.handlers = [self]

    def __exit__(self, exc_type=None, exc_val=None, exc_tb=None):
        for logger_name in self.loggers:
            logger = logging.getLogger(logger_name)
            logger.handlers, logger.propagate = self.old_params[logger_name]

    def __call__(self, func):
        @wraps(func)
        def deco(*args, **kwargs):
            with self:
                return func(*args, **kwargs)
        return deco

    def emit(self, record):
        pass


class MungedTracebackLogRecord(logging.LogRecord):
    """≙ ``MungedTracebackLogRecord`` (``:826-831``): un registro cuyo
    ``Traceback`` deja de parecer un error real a quien lea el log."""

    def getMessage(self):
        return super().getMessage().replace(
            'Traceback (most recent call last):',
            '_Traceback_ (most recent call last):',
        )


class lower_logging(logging.Handler):
    """≙ ``lower_logging`` (``:786-823``): baja temporalmente el nivel máximo
    del log raíz; lo que lo supera se reetiqueta y se anota en
    ``had_error_log``."""

    def __init__(self, max_level, to_level=None):
        super().__init__()
        self.old_handlers = None
        self.old_propagate = None
        self.had_error_log = False
        self.max_level = max_level
        self.to_level = to_level or max_level

    def __enter__(self):
        logger = logging.getLogger()
        self.old_handlers = logger.handlers[:]
        self.old_propagate = logger.propagate
        logger.propagate = False
        logger.handlers = [self]
        self.had_error_log = False
        return self

    def __exit__(self, exc_type=None, exc_val=None, exc_tb=None):
        logger = logging.getLogger()
        logger.handlers = self.old_handlers
        logger.propagate = self.old_propagate

    def emit(self, record):
        if record.levelno > self.max_level:
            record.levelname = f'_{record.levelname}'
            record.levelno = self.to_level
            self.had_error_log = True
            if MungedTracebackLogRecord.__base__ is logging.LogRecord:
                MungedTracebackLogRecord.__bases__ = (record.__class__,)
            record.__class__ = MungedTracebackLogRecord
        if logging.getLogger(record.name).isEnabledFor(record.levelno):
            for handler in self.old_handlers:
                if handler.level <= record.levelno:
                    handler.emit(record)


class ConstantMapping(Mapping):
    """≙ ``ConstantMapping`` (``:853-879``): un mapeo inmutable que devuelve
    el mismo valor para toda clave, vacío al medirlo o recorrerlo."""
    __slots__ = ['_value']

    def __init__(self, val):
        self._value = val

    def __len__(self):
        return 0

    def __iter__(self):
        return iter([])

    def __getitem__(self, item):
        return self._value


class Callbacks:
    """≙ ``Callbacks`` (``:1110-1184``): una cola de funciones que ``run``
    llama en orden de alta, y después vacía junto con ``data``."""
    __slots__ = ['_funcs', 'data']

    def __init__(self):
        self._funcs = collections.deque()
        self.data = {}

    def add(self, func):
        """Añade la función dada."""
        self._funcs.append(func)

    def run(self):
        """Llama a todas las funciones en orden y limpia los datos."""
        while self._funcs:
            func = self._funcs.popleft()
            func()
        self.clear()

    def clear(self):
        """Retira las funciones y los datos."""
        self._funcs.clear()
        self.data.clear()

    def __len__(self):
        return len(self._funcs)


class ReversedIterable(Reversible):
    """≙ ``ReversedIterable`` (``:1187-1198``): recorre otro iterable al
    revés."""
    __slots__ = ['iterable']

    def __init__(self, iterable):
        self.iterable = iterable

    def __iter__(self):
        return reversed(self.iterable)

    def __reversed__(self):
        return iter(self.iterable)


def submap(mapping, keys):
    """≙ ``submap`` (``:1229-1238``): copia de ``mapping`` con sólo
    ``keys``."""
    keys = frozenset(keys)
    return {key: mapping[key] for key in mapping if key in keys}


class Reverse(object):
    """≙ ``Reverse`` (``:1241-1257``): envuelve un valor e invierte su orden,
    para mezclar en una clave de orden tramos ascendentes y descendentes."""
    __slots__ = ['val']

    def __init__(self, val):
        self.val = val

    def __eq__(self, other):
        return self.val == other.val

    def __ne__(self, other):
        return self.val != other.val

    def __ge__(self, other):
        return self.val <= other.val

    def __gt__(self, other):
        return self.val < other.val

    def __le__(self, other):
        return self.val >= other.val

    def __lt__(self, other):
        return self.val > other.val


class replace_exceptions(ContextDecorator):
    """≙ ``replace_exceptions`` (``:1259-1302``): esconde ciertas excepciones
    tras otra, como decorador o gestor de contexto. Si ``by`` es una clase y
    la original trae mensaje, el mensaje viaja."""

    def __init__(self, *exceptions, by):
        if not exceptions:
            raise ValueError("Missing exceptions")
        wrong_exc = next((exc for exc in exceptions
                          if not issubclass(exc, Exception)), None)
        if wrong_exc:
            raise TypeError(f"{wrong_exc} is not an exception class.")
        self.exceptions = exceptions
        self.by = by

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        if exc_type is not None and issubclass(exc_type, self.exceptions):
            if isinstance(self.by, type) and exc_value.args:
                raise self.by(exc_value.args[0]) from exc_value
            raise self.by from exc_value


def get_flag(country_code):
    """≙ ``get_flag`` (``:1946-1951``): el emoji de bandera del código de país,
    compuesto por sus dos indicadores regionales."""
    return "".join(chr(int(f"1f1{ord(c) + 165:02x}", base=16))
                   for c in country_code)


def hash_sign(env, scope, message_values, expiration=None,
              expiration_hours=None):
    """Un token firmado y apto para URL — ≙ ``hash_sign`` (``odoo19c:
    odoo/tools/misc.py:1802-1826``).

    Parecido a un JWT y en la línea de :func:`hmac`: versión ``\\x01``, la
    caducidad en 8 bytes, el HMAC SHA-256 y el mensaje en JSON, todo en
    ``base64`` sin relleno. ``expiration`` es un ``datetime`` o un
    ``timedelta``; ``expiration_hours``, horas desde ahora. No los dos.
    """
    assert not (expiration and expiration_hours)
    assert message_values is not None
    if expiration_hours:
        expiration = (datetime.datetime.now()
                      + datetime.timedelta(hours=expiration_hours))
    elif isinstance(expiration, datetime.timedelta):
        expiration = datetime.datetime.now() + expiration
    expiration_timestamp = 0 if not expiration else int(expiration.timestamp())
    message_strings = json.dumps(message_values)
    signed = f'1:{message_strings}:{expiration_timestamp}'
    hash_value = hmac(env, scope, signed, hash_function=hashlib.sha256)
    token = (b"\x01" + expiration_timestamp.to_bytes(8, 'little')
             + bytes.fromhex(hash_value) + message_strings.encode())
    return base64.urlsafe_b64encode(token).decode().rstrip('=')


def verify_hash_signed(env, scope, payload):
    """Los valores de un token de :func:`hash_sign`, o ``None`` si no vale —
    ≙ ``verify_hash_signed`` (``odoo19c: odoo/tools/misc.py:1829-1851``).

    La comparación del HMAC es en tiempo constante; un token caducado o de
    otro ámbito da ``None``, y una versión desconocida es ``ValueError``.
    """
    token = base64.urlsafe_b64decode(payload.encode() + b'===')
    version = token[:1]
    if version != b'\x01':
        raise ValueError('Unknown token version')
    expiration_value = token[1:9]
    hash_value = token[9:41].hex()
    message = token[41:].decode()
    expiration_value = int.from_bytes(expiration_value, byteorder='little')
    hash_value_expected = hmac(env, scope, f'1:{message}:{expiration_value}',
                               hash_function=hashlib.sha256)
    now = datetime.datetime.now().timestamp()
    if consteq(hash_value, hash_value_expected) and (
            expiration_value == 0 or now < expiration_value):
        return json.loads(message)
    return None


def limited_field_access_token(record, field_name, timestamp=None, *, scope):
    """Un token que da acceso a un campo de un registro, con caducidad — ≙
    ``limited_field_access_token`` (``odoo19c: odoo/tools/misc.py:1854-1887``).

    Sin ``timestamp`` se deriva uno determinista dentro de un periodo de 14
    días —para que el navegador pueda cachear— que caduca a lo sumo a los 42,
    con una dispersión por registro y campo para que no venzan todos a la vez.
    """
    record.ensure_one()
    if not timestamp:
        unique_str = repr((record._name, record.id, field_name))
        two_weeks = 1209600  # 2 * 7 * 24 * 60 * 60
        start_of_period = int(time.time()) // two_weeks * two_weeks
        adler32_max = 4294967295
        jitter = two_weeks * zlib.adler32(unique_str.encode()) // adler32_max
        timestamp = hex(start_of_period + 2 * two_weeks + jitter)
    message = (record._name, record.id, field_name, timestamp)
    token = hmac(record.env(su=True), scope, message)
    return f"{token}o{timestamp}"


def verify_limited_field_access_token(record, field_name, access_token, *,
                                      scope):
    """¿Da ``access_token`` acceso al campo del registro? — ≙
    ``verify_limited_field_access_token`` (``odoo19c:
    odoo/tools/misc.py:1890-1912``): el formato, el registro, el campo, el
    ámbito y la caducidad tienen que casar."""
    *_, timestamp = access_token.rsplit("o", 1)
    expected = limited_field_access_token(record, field_name, timestamp,
                                          scope=scope)
    if not consteq(access_token, expected):
        return False
    expires = datetime.datetime.fromtimestamp(int(timestamp, 16))
    return datetime.datetime.now() < expires


def format_frame(frame) -> str:
    """≙ ``format_frame`` (``odoo19c: odoo/tools/misc.py:1954-1956``):
    ``<función> <archivo>:<línea>`` de un marco, para nombrar a quien llama."""
    code = frame.f_code
    return f'{code.co_name} {code.co_filename}:{frame.f_lineno}'


def dumpstacks(sig=None, frame=None, thread_idents=None,
               log_level=logging.INFO):
    """≙ ``dumpstacks`` (``odoo19c: odoo/tools/misc.py:882-934``).

    Manejador de señal: registra la pila de cada hilo vivo, o de los hilos de
    ``thread_idents``, con los atributos que el servidor cuelga del hilo.

    Divergencia declarada: el bloque de *greenlets* de la fuente depende de
    ``odoo.evented`` (el servidor gevent). Este árbol no tiene modo
    *evented*, así que no hay greenlets que volcar.
    """
    code = []

    def extract_stack(stack):
        for filename, lineno, name, line in traceback.extract_stack(stack):
            yield 'File: "%s", line %d, in %s' % (filename, lineno, name)
            if line:
                yield "  %s" % (line.strip(),)

    threads_info = {th.ident: {'repr': repr(th),
                               'uid': getattr(th, 'uid', 'n/a'),
                               'dbname': getattr(th, 'dbname', 'n/a'),
                               'url': getattr(th, 'url', 'n/a'),
                               'query_count': getattr(th, 'query_count',
                                                      'n/a'),
                               'query_time': getattr(th, 'query_time', None),
                               'perf_t0': getattr(th, 'perf_t0', None)}
                    for th in threading.enumerate()}
    for thread_id, stack in sys._current_frames().items():
        if not thread_idents or thread_id in thread_idents:
            thread_info = threads_info.get(thread_id, {})
            query_time = thread_info.get('query_time')
            perf_t0 = thread_info.get('perf_t0')
            remaining_time = None
            if query_time is not None and perf_t0:
                remaining_time = '%.3f' % (time.time() - perf_t0 - query_time)
                query_time = '%.3f' % query_time
            code.append("\n# Thread: %s (db:%s) (uid:%s) (url:%s) "
                        "(qc:%s qt:%s pt:%s)" %
                        (thread_info.get('repr', thread_id),
                         thread_info.get('dbname', 'n/a'),
                         thread_info.get('uid', 'n/a'),
                         thread_info.get('url', 'n/a'),
                         thread_info.get('query_count', 'n/a'),
                         query_time or 'n/a',
                         remaining_time or 'n/a'))
            for line in extract_stack(stack):
                code.append(line)

    _logger.log(log_level, "\n".join(code))
