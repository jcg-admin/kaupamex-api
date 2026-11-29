"""
Descubrimiento de addons y lectura de manifiestos — fiel a
``odoo/modules/module.py``.

Conserva la superficie pública de la referencia (``MANIFEST_NAMES``,
``_DEFAULT_MANIFEST``, ``Manifest``, ``get_module_path``, ``load_manifest``,
``get_manifest``, ``get_modules``, ``get_modules_with_version``,
``adapt_version``, ``check_version``, ``MissingDependency``,
``check_python_external_dependency``) para que un addon portado se lea como su
fuente.

**Divergencias deliberadas** frente a la referencia:

- ``load_openerp_module`` / ``load_script`` / los ``UpgradeHook``: NO se
  portan. Son el importador dinámico de Odoo (``sys.meta_path``); aquí los
  addons son paquetes Python normales y los importa Python.
- ``get_resource_from_path``: NO se porta (sirve al servidor de assets de
  Odoo). ``get_module_icon`` sí, con ``Manifest`` completa
  (``designs/modules-manifest-class.md``).
- ``initialize_sys_path`` **sí** se porta, con una divergencia de firma:
  recibe la lista a extender en vez de mutar ``odoo.addons.__path__`` por
  import. La referencia puede importar ``odoo.addons`` aquí porque su
  ``odoo/addons/`` es un paquete de namespace sin código; el nuestro tiene
  ``__init__.py``, así que importarlo desde este módulo cerraría un ciclo
  (``addons`` → ``modules.module`` → ``addons``) que ``no-lazy-imports.md``
  prohíbe resolver con un import diferido. El parámetro es el arreglo
  estructural que esa regla pide.
- La tercera fuente de raíces de la referencia (``addons_data_dir``, los
  addons descargados en caliente) NO aplica: este árbol no instala addons en
  tiempo de ejecución.
- ``version`` se normaliza contra ``release.series`` de Kaupamex, no contra la
  serie de Odoo — ``adapt_version`` es fiel en forma, no en el valor.
"""

from __future__ import annotations

import ast
import copy
import functools
import importlib
import importlib.metadata
import importlib.util
import logging
import os
import re
import typing
from collections.abc import Iterable, Mapping
from os.path import join as opj
from pathlib import Path

from django.conf import settings
from packaging.requirements import InvalidRequirement, Requirement

import release
import tools.misc

_logger = logging.getLogger(__name__)

MODULE_NAME_RE = re.compile(r'^\w{1,256}$')
MANIFEST_NAMES = ['__manifest__.py']
README = ['README.rst', 'README.md', 'README.txt', 'README']

# Las dos raíces de addons, ≙ ``config.addons_base_dir`` y
# ``config.addons_community_dir`` de la referencia. Allí ``root_path`` es el
# paquete ``odoo/``; aquí es ``src/``, así que la comunidad cae en la raíz del
# repositorio — la misma relación padre/hijo, no una elección nuestra.
#
#   referencia                       aquí
#   odoo/addons/   → base + test_*   src/addons/   → base
#   addons/        → los 629         <repo>/addons/ → los 90
#
# El reparto NO es estético: ``base`` es el único addon del que el núcleo
# depende para arrancar, y por eso viaja con él.
ADDONS_BASE_DIR = Path(__file__).resolve().parent.parent / 'addons'
ADDONS_COMMUNITY_DIR = ADDONS_BASE_DIR.parent.parent / 'addons'

# Orden de resolución: base primero, igual que la referencia, que arranca con
# ``addons_base_dir`` ya presente en ``__path__`` y APENDA el resto.
ADDONS_PATHS = (ADDONS_BASE_DIR, ADDONS_COMMUNITY_DIR)


def initialize_sys_path(path_list: list[str]) -> None:
    """Extiende el namespace ``addons`` con las raíces legibles. ≙ referencia.

    Idempotente y tolerante: una raíz ausente o sin permiso de lectura se
    omite en silencio, como en la referencia (``os.access(path, os.R_OK)``).
    Lo llama ``addons/__init__.py`` — el momento más temprano posible, porque
    Django importa ``addons.<x>`` al procesar ``INSTALLED_APPS``, antes de que
    corra ningún punto de entrada nuestro (``manage.py``, ``kaupamex-bin``,
    wsgi o pytest-django).
    """
    for path in ADDONS_PATHS:
        entry = str(path)
        if os.access(entry, os.R_OK) and entry not in path_list:
            path_list.append(entry)


# Defaults del manifest. Calca ``_DEFAULT_MANIFEST`` de la referencia, podado a
# las claves que este árbol puede honrar: se omiten las de temas de website
# (``configurator_snippets``, ``images_preview_theme``, …), las de
# assets QWeb y
# los hooks del instalador dinámico, porque no hay quién las consuma. Declarar
# claves que nadie lee es peor que no declararlas: aparentan contrato.
_DEFAULT_MANIFEST = {
    # Obligatorias, sin default: author, license, name.
    'application': False,
    'auto_install': False,
    'category': 'Uncategorized',
    'countries': [],
    'depends': [],
    'description': '',
    'external_dependencies': {},
    'installable': True,
    'sequence': 100,
    'summary': '',
    'version': '1.0',
}

_MANDATORY = ('name', 'license')


class MissingDependency(Exception):
    """Dependencia externa declarada que no está instalada.

    ≙ ``MissingDependency`` (``odoo19c: odoo/modules/module.py:582-585``):
    guarda la dependencia en ``dependency`` —la lee
    ``ir.module.module.check_external_dependencies``— y formatea el mensaje
    con ella. La levantan ``check_python_external_dependency`` y
    ``Manifest.check_manifest_dependencies``.
    """

    def __init__(self, msg_template: str, dependency: str):
        self.dependency = dependency
        super().__init__(msg_template.format(dependency=dependency))


class Manifest(Mapping[str, typing.Any]):
    """The manifest data of a module.

    ≙ ``Manifest`` (``odoo19c: odoo/modules/module.py:177-337``), con todos
    sus miembros. El recorrido de ``odoo.addons.__path__`` de la fuente se
    hace aquí sobre :data:`ADDONS_PATHS`, el mismo sustituto que
    :func:`get_module_path` e :func:`initialize_sys_path` ya usan
    (``designs/modules-manifest-class.md``).
    """

    def __init__(self, *, path: str, manifest_content: dict):
        assert os.path.isabs(path), "path of module must be absolute"
        self.path = path
        _, self.name = os.path.split(path)
        if not MODULE_NAME_RE.match(self.name):
            raise FileNotFoundError(f"Invalid module name: {self.name}")
        self.__manifest_content = manifest_content

    @property
    def addons_path(self) -> str:
        parent_path, name = os.path.split(self.path)
        assert name == self.name
        return parent_path

    @functools.cached_property
    def __manifest_cached(self) -> dict:
        """Parsed and validated manifest data from the file."""
        return _load_manifest(self.name, self.__manifest_content)

    @functools.cached_property
    def description(self):
        """The description of the module defaulting to the README file."""
        if (desc := self.__manifest_cached.get('description')):
            return desc
        for file_name in README:
            try:
                with tools.misc.file_open(opj(self.path, file_name)) as f:
                    return f.read()
            except OSError:
                # silent OK because cada nombre de ``README`` es un candidato:
                # su ausencia pasa al siguiente, y sin ninguno la descripción
                # es ``''``, como en la fuente.
                pass
        return ''

    @functools.cached_property
    def version(self):
        try:
            return self.__manifest_cached['version']
        except Exception:
            return adapt_version('1.0')

    @functools.cached_property
    def icon(self) -> str:
        return get_module_icon(self.name)

    @functools.cached_property
    def static_path(self) -> str | None:
        static_path = opj(self.path, 'static')
        manifest = self.__manifest_cached
        if ((manifest['installable'] or manifest['assets'])
                and os.path.isdir(static_path)):
            return static_path
        return None

    def __getitem__(self, key: str):
        if key in ('description', 'icon', 'addons_path', 'version',
                   'static_path'):
            return getattr(self, key)
        return copy.deepcopy(self.__manifest_cached[key])

    def raw_value(self, key):
        return copy.deepcopy(self.__manifest_cached.get(key))

    def __iter__(self):
        manifest = self.__manifest_cached
        yield from manifest
        for key in ('description', 'icon', 'addons_path', 'version',
                    'static_path'):
            if key not in manifest:
                yield key

    def check_manifest_dependencies(self) -> None:
        """Check that the dependecies of the manifest are available.

        - Checking for external python dependencies
        - Checking binaries are available in PATH

        On missing dependencies, raise an error.
        """
        depends = self.get('external_dependencies')
        if not depends:
            return
        for pydep in depends.get('python', []):
            check_python_external_dependency(pydep)

        for binary in depends.get('bin', []):
            try:
                tools.misc.find_in_path(binary)
            except OSError:
                msg = "Unable to find {dependency!r} in path"
                raise MissingDependency(msg, binary)

    def __bool__(self):
        return True

    def __len__(self):
        return sum(1 for _ in self)

    def __repr__(self):
        return f'Manifest({self.name})'

    # limit cache size because this may get called from any module with any
    # input
    @staticmethod
    @functools.lru_cache(10_000)
    def _get_manifest_from_addons(module: str) -> Manifest | None:
        """Get the module's manifest from a name. Searching only in addons
        paths."""
        for adp in ADDONS_PATHS:
            if manifest := Manifest._from_path(opj(adp, module)):
                return manifest
        return None

    @staticmethod
    def for_addon(module_name: str, *,
                  display_warning: bool = True) -> Manifest | None:
        """Get the module's manifest from a name.

        :param module: module's name
        :param display_warning: log a warning if the module is not found
        """
        if not MODULE_NAME_RE.match(module_name):
            # invalid module name
            return None
        if mod := Manifest._get_manifest_from_addons(module_name):
            return mod
        if display_warning:
            _logger.warning('module %s: manifest not found', module_name)
        return None

    @staticmethod
    def _from_path(path: str, env=None) -> Manifest | None:
        """Given a path, read the manifest file."""
        for manifest_name in MANIFEST_NAMES:
            try:
                with tools.misc.file_open(
                        opj(path, manifest_name), env=env) as f:
                    manifest_content = ast.literal_eval(f.read())
            except OSError:
                # silent OK because un directorio sin manifiesto no es un
                # módulo: el desenlace es ``None`` tras probar cada nombre.
                pass
            except Exception:
                _logger.debug("Failed to parse the manifest file at %r",
                              path, exc_info=True)
            else:
                return Manifest(path=path, manifest_content=manifest_content)
        return None

    @staticmethod
    def all_addon_manifests() -> list[Manifest]:
        """Read all manifests in the addons paths."""
        modules: dict[str, Manifest] = {}
        for adp in ADDONS_PATHS:
            if not os.path.isdir(adp):
                _logger.warning("addons path is not a directory: %s", adp)
                continue
            for file_name in os.listdir(adp):
                if file_name in modules:
                    continue
                if mod := Manifest._from_path(opj(adp, file_name)):
                    assert file_name == mod.name
                    modules[file_name] = mod
        return sorted(modules.values(), key=lambda m: m.name)


def get_module_path(module: str, display_warning: bool = True) -> str | None:
    """Ruta del addon, o ``None`` si no existe. ≙ referencia.

    Recorre las raíces en orden y devuelve la primera que lo contenga — la
    misma precedencia que ``for adp in odoo.addons.__path__`` de la
    referencia. Un addon presente en las dos raíces resuelve por ``base``.
    """
    for root in ADDONS_PATHS:
        path = root / module
        if (path / '__init__.py').is_file():
            return str(path)
    return None


def _load_manifest(module: str, manifest_content: dict) -> dict:
    """
    Aplica defaults y deriva campos. ≙ ``_load_manifest`` de la referencia.
    """
    # ``:421`` — copia profunda: un manifest no comparte sus listas con el
    # default ni con el siguiente.
    manifest = copy.deepcopy(_DEFAULT_MANIFEST)
    manifest.update(manifest_content)
    # ``author`` es obligatorio en la referencia; aquí se deriva del release
    # cuando el addon no lo declara, porque todos son first-party (divergencia
    # declarada frente a ``:424-430``, que cae a contributors/maintainer).
    manifest.setdefault('author', release.author)
    if not manifest.get('license'):
        # ``:432-434``
        manifest['license'] = 'LGPL-3'
    # ``:436-440`` — sólo ``base`` puede no depender de nada.
    if module == 'base':
        manifest['depends'] = []
    elif not manifest['depends']:
        manifest['depends'] = ['base']
    depends = manifest['depends']
    # ``:445-458`` — ``auto_install`` queda ``False`` o el conjunto de
    # dependencias que lo disparan: ``True`` son todas, ``[]`` es «siempre».
    if isinstance(manifest['auto_install'], Iterable):
        manifest['auto_install'] = auto_install_set = set(
            manifest['auto_install'])
        non_dependencies = auto_install_set.difference(depends)
        assert not non_dependencies, (
            "auto_install triggers must be dependencies,"
            f" found non-dependencies [{', '.join(non_dependencies)}]"
            f" for module {module}"
        )
    elif manifest['auto_install']:
        manifest['auto_install'] = set(depends)
    # La versión (``:460-466``) espera la decisión sobre la serie: ver el
    # addendum de ``designs/orm-modules-db-initialize-0058.md``.
    manifest['version'] = adapt_version(str(manifest['version']))
    if isinstance(manifest['depends'], (list, tuple)):
        manifest['depends'] = list(manifest['depends'])
    return manifest


def load_manifest(module: str, mod_path: str | None = None) -> dict:
    """Lee el ``__manifest__.py`` del addon y devuelve el dict con defaults.

    Devuelve ``{}`` si el addon no existe o no tiene manifest — igual que la
    referencia, que trata la ausencia como "no es un módulo", no como error.

    El manifest se evalúa con ``ast.literal_eval``, **no** con ``eval``: es un
    literal de datos y no debe poder ejecutar código.
    """
    mod_path = mod_path or get_module_path(module, display_warning=False)
    if not mod_path:
        return {}

    for name in MANIFEST_NAMES:
        manifest_path = Path(mod_path) / name
        if manifest_path.is_file():
            break
    else:
        return {}

    try:
        content = ast.literal_eval(manifest_path.read_text(encoding='utf-8'))
    except (ValueError, SyntaxError) as exc:
        raise ValueError(
            f'{module}: manifest ilegible ({manifest_path}): {exc}'
        ) from exc

    if not isinstance(content, dict):
        raise ValueError(
            f'{module}: el manifest debe ser un dict, no'
            f' {type(content).__name__}'
        )

    missing = [k for k in _MANDATORY if k not in content]
    if missing:
        raise ValueError(
            f'{module}: faltan claves obligatorias en el manifest: {missing}'
        )

    return _load_manifest(module, content)


def get_manifest(module: str,
                 mod_path: str | None = None) -> Mapping[str, typing.Any]:
    """
    Get the module manifest.

    ≙ ``get_manifest`` (``odoo19c: odoo/modules/module.py:472-489``).

    :param str module: The name of the module (sale, purchase, ...).
    :param Optional[str] mod_path: The optional path to the module on
        the file-system. If not set, it is determined by scanning the
        addons-paths.
    :returns: The module manifest as a dict or an empty dict
        when the manifest was not found.
    """
    if mod_path:
        mod = Manifest._from_path(mod_path)
        if mod and mod.name != module:
            raise ValueError(f"Invalid path for module {module}: {mod_path}")
    else:
        mod = Manifest.for_addon(module, display_warning=False)
    return mod if mod is not None else {}


def get_module_icon(module: str) -> str:
    """ Get the path to the module's icon. Invalid module names are accepted.

    ≙ ``get_module_icon`` (``odoo19c: odoo/modules/module.py:380-396``).
    """
    manifest = Manifest.for_addon(module, display_warning=False)
    if manifest and 'icon' in manifest.__dict__:
        # we have a value in the cached property
        return manifest.icon
    fpath = ''
    if manifest:
        fpath = manifest.raw_value('icon') or ''
        fpath = fpath.lstrip('/')
    if not fpath:
        fpath = f"{module}/static/description/icon.png"
    try:
        tools.misc.file_path(fpath)
        return "/" + fpath
    except FileNotFoundError:
        return "/base/static/description/icon.png"


def get_modules() -> list[str]:
    """Todos los addons del árbol (tengan manifest o no). ≙ referencia.

    Criterio: directorio con ``__init__.py`` bajo alguna raíz de addons. Es
    más ancho que "tiene manifest" a propósito — así ``get_modules()`` mide el
    universo real y el hueco de manifiestos es visible en vez de invisible.

    Devuelve nombres únicos: un addon presente en las dos raíces se cuenta una
    vez, no dos. Sin el ``set`` el conteo mentiría en cuanto alguien sombreara
    un addon de ``base`` desde la comunidad.
    """
    nombres = {
        p.name
        for root in ADDONS_PATHS
        if root.is_dir()
        for p in root.iterdir()
        if p.is_dir() and (p / '__init__.py').is_file()
    }
    return sorted(nombres)


def get_modules_with_version() -> dict[str, str]:
    """``{addon: version}`` de los addons **con** manifest. ≙ referencia."""
    out = {}
    for module in get_modules():
        manifest = load_manifest(module)
        if manifest:
            out[module] = manifest['version']
    return out


def adapt_version(version: str) -> str:
    """Prefija la serie de la plataforma si el addon declara sólo la suya.

    Fiel en forma a la referencia (que antepone ``release.series``), con **su**
    serie: aquí es la de Kaupamex, no la de Odoo.
    """
    serie = release.series
    if version == serie or version.startswith(f'{serie}.'):
        return version
    return f'{serie}.{version}'


def check_version(version: str, should_raise: bool = True) -> bool:
    """
    ¿La versión del addon pertenece a la serie de la plataforma? ≙ referencia.
    """
    if version.startswith(f'{release.series}.'):
        return True
    if should_raise:
        raise ValueError(
            f'La versión {version!r} no pertenece a la serie'
            f' {release.series!r}'
        )
    return False


def check_python_external_dependency(pydep: str) -> None:
    """≙ ``check_python_external_dependency``
    (``odoo19c: odoo/modules/module.py:588-612``), con su cuerpo.

    Verifica una dependencia de ``manifest['external_dependencies']
    ['python']``: la especificación se lee con ``Requirement``, un marcador
    que no aplica la descarta, y la distribución se busca por su nombre en
    ``importlib.metadata``; sólo si falta se intenta importar por el nombre
    dado. Levanta ``MissingDependency`` si falta o si su versión no cumple
    el especificador, y ``ValueError`` si la especificación es inválida.
    """
    try:
        requirement = Requirement(pydep)
    except InvalidRequirement as e:
        msg = f"{pydep} is an invalid external dependency specification: {e}"
        raise ValueError(msg) from e
    if requirement.marker and not requirement.marker.evaluate():
        _logger.debug(
            "Ignored external dependency %s because environment markers do "
            "not match",
            pydep
        )
        return
    try:
        version = importlib.metadata.version(requirement.name)
    except importlib.metadata.PackageNotFoundError as e:
        try:
            # keep compatibility with module name but log a warning instead
            # of info
            importlib.import_module(pydep)
            _logger.warning(
                "python external dependency on '%s' does not appear o be a "
                "valid PyPI package. Using a PyPI package name is "
                "recommended.", pydep)
            return
        except ImportError:
            # silent OK because the fall-through raises MissingDependency below
            pass
        msg = "External dependency {dependency!r} not installed: %s" % (e,)
        raise MissingDependency(msg, pydep) from e
    if requirement.specifier and not requirement.specifier.contains(version):
        msg = (f"External dependency version mismatch: {{dependency}} "
               f"(installed: {version})")
        raise MissingDependency(msg, pydep)


def installed_addon_names():
    """Nombres de addon que ``INSTALLED_APPS`` carga.

    Se derivan de la lista efectiva de Django, no del texto del settings: es el
    hecho de qué está cargado, no lo que un archivo dice. Es el conjunto que
    el ciclo de instalación (``modules.loading.load_modules``) instala y el
    que ``update_module_list`` usa para su informe de ``auto_install``.
    """
    return {
        app.rsplit('.', 1)[-1]
        for app in settings.INSTALLED_APPS
        if app.startswith('addons.')
    }
