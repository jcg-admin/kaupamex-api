"""Accesores de configuración multi-DB (fiel a ``odoo.tools.config``).

Odoo lee ``config['dbfilter']`` / ``config['db_name']`` / ``config['list_db']`` /
``config['db_template']`` de su parser de config. Aquí el equivalente son las
settings ``MULTIDB_*`` de Django, centralizadas en accesores tipados para no
esparcir ``getattr(settings, ...)`` por el código (== ``odoo.tools.config`` como
punto único de acceso a la configuración).
"""
from pathlib import Path

from django.conf import settings

# Encoding y plantilla canónicos del proyecto (== ``config['db_template']`` de
# Odoo). Tras migrar el motor a PostgreSQL esto converge con la referencia:
# ``ENCODING 'unicode'`` + ``TEMPLATE template0``
# (``odoo19c: odoo/service/db.py:_create_empty_database``).
#
# Sustituyen a ``_DEFAULT_CHARSET``/``_DEFAULT_COLLATION`` (``utf8mb4`` /
# ``utf8mb4_unicode_ci``), que eran MariaDB-only: allá la collation
# acento-insensible hacía de ``unaccent`` (SOL-089); aquí la referencia usa la
# extensión ``unaccent``, que es lo que ``create_empty_database`` instala.
_DEFAULT_ENCODING = 'unicode'
_DEFAULT_TEMPLATE = 'template0'
_DEFAULT_MAINTENANCE_DB = 'postgres'


def dbfilter():
    """Regex host→db (== ``config['dbfilter']``). ``''`` si no está configurado."""
    return getattr(settings, 'MULTIDB_DBFILTER', '') or ''


def database_whitelist():
    """Lista blanca de bases expuestas (== ``config['db_name']``), o ``None``."""
    return getattr(settings, 'MULTIDB_DATABASE', None)


def management_enabled():
    """¿Gestión de bases habilitada? (== ``config['list_db']``). Default ``True``."""
    return getattr(settings, 'MULTIDB_MANAGEMENT_ENABLED', True)


def maintenance_db():
    """Base de mantenimiento para el DDL de bases (== ``db_connect('postgres')``).

    PostgreSQL exige estar conectado a **otra** base para crear o soltar una, y
    ``postgres`` es la que existe siempre. MariaDB no necesitaba equivalente:
    su ``CREATE DATABASE`` corría sobre la conexión actual.
    """
    return getattr(settings, 'MULTIDB_MAINTENANCE_DB', _DEFAULT_MAINTENANCE_DB)


def db_encoding():
    """Encoding para ``CREATE DATABASE`` (== ``ENCODING 'unicode'`` de Odoo)."""
    return getattr(settings, 'MULTIDB_DB_ENCODING', _DEFAULT_ENCODING)


def db_template():
    """Plantilla de ``CREATE DATABASE`` (== ``config['db_template']``).

    ``template0`` es el que permite fijar encoding/collation propios; con
    ``template1`` PostgreSQL los hereda y rechaza el override.
    """
    return getattr(settings, 'MULTIDB_DB_TEMPLATE', _DEFAULT_TEMPLATE)


def root_path():
    """Raíz del paquete del producto — ≙ ``config.root_path`` de la referencia.

    Allá es el directorio del paquete ``odoo/``; aquí es ``src/``, que es la
    misma relación (ver el comentario de ``modules.module.ADDONS_PATHS``, donde
    esa correspondencia ya se declara). La consume el cargador de datos para
    localizar ``import_xml.rng``, igual que ``convert_xml_import`` allá.
    """
    return str(Path(__file__).resolve().parent.parent)


def test_enable():
    """≙ ``config['test_enable']`` — ¿corre la aplicación bajo pruebas?

    La fuente lo lee de su bandera de línea de comandos; aquí el equivalente
    es que el módulo de settings cargado sea el de pruebas
    (``config.settings.testing``), que es la única forma en que este árbol
    entra en modo de prueba.
    """
    return settings.SETTINGS_MODULE.endswith('.testing')


def default_productivity_apps():
    """≙ ``config['default_productivity_apps']`` — ¿instalar las apps de
    productividad al instalar ``base_install_request``?

    La fuente lo declara opción sólo de archivo, booleana y apagada por
    defecto (``odoo19c: odoo/tools/config.py:210``). Aquí el archivo de
    configuración son las settings: ``DEFAULT_PRODUCTIVITY_APPS``, ausente
    equivale a ``False``.
    """
    return bool(getattr(settings, 'DEFAULT_PRODUCTIVITY_APPS', False))


def dev_mode():
    """≙ ``config['dev_mode']`` — la lista de modos de desarrollo activos.

    La fuente la puebla desde ``--dev=qweb,reload,…``; aquí la única fuente
    de verdad del modo de desarrollo es ``DEBUG``, así que la lista es
    ``['qweb']`` con ``DEBUG`` encendido y vacía en producción. Se devuelve
    una lista y no un booleano para conservar el contrato
    (``'qweb' in config['dev_mode']``).
    """
    return ['qweb'] if settings.DEBUG else []


def bin_path():
    """≙ ``config['bin_path']`` — directorio extra de binarios externos.

    La fuente lo añade al ``PATH`` heredado antes de resolver un ejecutable
    (``odoo19c: odoo/tools/misc.py:find_in_path``), para el despliegue donde el
    binario auxiliar no vive en una ruta del sistema. Aquí el equivalente es la
    setting ``BIN_PATH``; vacía significa "sólo el ``PATH`` del proceso".
    """
    return getattr(settings, 'BIN_PATH', '') or ''


def pg_path():
    """≙ ``config['pg_path']`` — directorio de las herramientas de PostgreSQL.

    Gobierna dónde se busca ``pg_dump``/``pg_restore``
    (``odoo19c: odoo/tools/misc.py:find_pg_tool``). Con un cluster instalado
    por el gestor de paquetes los binarios están en el ``PATH`` y esta setting
    sobra; hace falta cuando conviven varias versiones de PostgreSQL y el
    volcado debe salir de una en concreto — un ``pg_dump`` más viejo que el
    servidor rehúsa con ``server version mismatch``.
    """
    return getattr(settings, 'PG_PATH', '') or ''


def http_port():
    """≙ ``config['http_port']`` — el puerto HTTP en que sirve la instancia.

    La fuente lo lee de su parser (por defecto 8069) y con él siembra
    ``web.base.url``. Aquí la instancia la sirve gunicorn, cuyo ``bind`` por
    defecto es ``127.0.0.1:8000`` (``setup/gunicorn.conf.py``); la setting
    ``HTTP_PORT`` lo fija si el despliegue escucha en otro.
    """
    return getattr(settings, 'HTTP_PORT', 8000)


def osv_memory_count_limit():
    """≙ ``config['osv_memory_count_limit']`` — tope de filas transitorias.

    ``odoo19c: odoo/tools/config.py:436-439`` lo declara con ``my_default=0``:
    sin tope. Aquí el valor sale de la setting ``OSV_MEMORY_COUNT_LIMIT``.
    """
    return int(getattr(settings, 'OSV_MEMORY_COUNT_LIMIT', 0))


def transient_age_limit():
    """≙ ``config['transient_age_limit']`` — vida ociosa de un transitorio.

    ``odoo19c: odoo/tools/config.py:440-443`` lo declara en horas con
    ``my_default=1.0``: un registro de asistente se conserva una hora. Aquí el
    valor sale de la setting ``TRANSIENT_AGE_LIMIT``.
    """
    return float(getattr(settings, 'TRANSIENT_AGE_LIMIT', 1.0))


# --- Transporte SMTP (≙ las opciones ``--email-from`` … ``--smtp-ssl-*``) ---
# La fuente las declara en su parser
# (``odoo19c: odoo/tools/config.py:350-366``)
# y ``ir.mail_server`` las lee con ``tools.config.get`` cuando no hay servidor
# configurado (``odoo19c: odoo/addons/base/models/ir_mail_server.py:480-493``).
# Aquí el equivalente son los ``EMAIL_*`` de Django; sus valores globales por
# defecto (``django.conf.global_settings``) coinciden con los de la fuente
# salvo los certificados, que allá son ``''`` y aquí ``None``.


def email_from():
    """≙ ``config['email_from']`` — remitente por defecto. Default ``''``."""
    return getattr(settings, 'DEFAULT_FROM_EMAIL', '') or ''


def from_filter():
    """≙ ``config['from_filter']`` — dominio o buzón del servidor. ``''``."""
    return getattr(settings, 'EMAIL_FROM_FILTER', '') or ''


def smtp_server():
    """≙ ``config['smtp_server']``. Default ``'localhost'``."""
    return getattr(settings, 'EMAIL_HOST', '') or 'localhost'


def smtp_port():
    """≙ ``config['smtp_port']``. Default ``25``."""
    return getattr(settings, 'EMAIL_PORT', None) or 25


def smtp_ssl():
    """≙ ``config['smtp_ssl']`` — la fuente lo usa como STARTTLS. ``False``."""
    return bool(getattr(settings, 'EMAIL_USE_TLS', False))


def smtp_user():
    """≙ ``config['smtp_user']``. Default ``''``."""
    return getattr(settings, 'EMAIL_HOST_USER', '') or ''


def smtp_password():
    """≙ ``config['smtp_password']``. Default ``''``."""
    return getattr(settings, 'EMAIL_HOST_PASSWORD', '') or ''


def smtp_ssl_certificate_filename():
    """≙ ``config['smtp_ssl_certificate_filename']``. Default ``''``."""
    return getattr(settings, 'EMAIL_SSL_CERTFILE', '') or ''


def smtp_ssl_private_key_filename():
    """≙ ``config['smtp_ssl_private_key_filename']``. Default ``''``."""
    return getattr(settings, 'EMAIL_SSL_KEYFILE', '') or ''


#: ≙ ``DEFAULT_SERVER_WIDE_MODULES`` (``odoo19c: odoo/tools/config.py:30``).
DEFAULT_SERVER_WIDE_MODULES = ['base', 'rpc', 'web']
#: ≙ ``REQUIRED_SERVER_WIDE_MODULES`` (``odoo19c: odoo/tools/config.py:31``).
REQUIRED_SERVER_WIDE_MODULES = ['base', 'web']


def skip_auto_install():
    """≙ ``config['skip_auto_install']`` — no instalar los ``auto_install``.

    La fuente lo declara opción de línea de comandos, apagada por defecto
    (``odoo19c: odoo/tools/config.py:237``). Aquí el archivo de
    configuración son las settings: ``SKIP_AUTO_INSTALL``, ausente equivale
    a ``False``.
    """
    return bool(getattr(settings, 'SKIP_AUTO_INSTALL', False))


def server_wide_modules():
    """≙ ``config['server_wide_modules']`` — los módulos de todo el servidor.

    La fuente la puebla desde ``--load`` (``:249``); vacía, toma
    ``DEFAULT_SERVER_WIDE_MODULES``, y antepone uno a uno los requeridos que
    falten (``:663-668``). Aquí la lista viene de ``SERVER_WIDE_MODULES``.
    """
    modules = list(getattr(settings, 'SERVER_WIDE_MODULES', None) or ())
    if not modules:
        modules = list(DEFAULT_SERVER_WIDE_MODULES)
    for module in REQUIRED_SERVER_WIDE_MODULES:
        if module not in modules:
            modules = [module] + modules
    return modules
