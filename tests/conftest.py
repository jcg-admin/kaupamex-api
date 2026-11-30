"""
conftest.py — Fixtures globales para kaupamex-api tests.
BD: kaupamex_core_qa (config.settings.testing)
"""
import os
import shutil
import subprocess
from pathlib import Path
from django.contrib.auth import get_user_model
from django.db import connection
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken
from django.core.cache import cache
from orm.domains import to_q

from addons.authz_password_policy.data import seed as password_policy_seed
from addons.authz_signup.data import seed as signup_flags_seed
from addons.authz_totp.data import seed as totp_params_seed
from addons.authz.models import Role, RoleAssignment
from addons.authz.services import SUPERADMIN_ROLE_CODE
from addons.base.models import SystemParameter
from addons.base.security.base_security import seed as base_rules_seed
from addons.base.security.ir_model_access import seed as base_acl_seed
from addons.base.data.res_country_data import seed as countries_seed
from addons.base.data.res_lang_data import seed as langs_seed
from addons.base.data.res_groups_data import seed as base_groups_seed
from addons.base_geolocalize.data import seed as geo_providers_seed
from addons.base_install_request.data import (
    seed as install_request_template_seed)
from addons.hr.data.hr_departure_reason_data import (
    seed as departure_reasons_seed,
)
from addons.sale.data.report_templates import seed as sale_report_view_seed
from addons.sale.security.ir_rules import seed as sale_rules_seed
from addons.sale_stock.data.report_templates import (
    seed as incoterm_extension_seed,
)
from addons.sale_subscription.security.ir_rules import (
    seed as subscription_rules_seed,
)
from addons.sale_subscription.data.res_company_data import (
    seed as bootstrap_company_seed,
)
from addons.mail.data import seed as mail_subtypes_seed
from addons.auto_backup.data import CRON_BACKUP
from addons.base.data import CRON_AUTOVACUUM, CRON_RES_USERS_DELETION
from addons.base.data.cron import sembrar_cron_vivo
from addons.base_automation.data import CRON_BASE_AUTOMATION_CHECK
from addons.helpdesk.data import CRON_AUTO_CLOSE_TICKETS
from addons.loyalty.data import CRON_EXPIRE_VOUCHERS
from addons.mail.data import CRON_EMAIL_QUEUE
from addons.website_sale.models.website import CRON_SEND_ABANDONED_CART_EMAIL
from tests.factories.user_factory import make_buyer  # noqa: F401 (re-export)
from addons.account_edi.data import CRON_EDI_NETWORK
from addons.analytic.data import seed_project_plan
from tests.fixtures import reference_tree
from django.apps import apps as django_apps
from addons.account.data import (seed_manual_payment_methods,
                                 seed_payment_sequence)
from addons.base.data.res_users_data import public_user_seed
from addons.base.data.res_users_data import seed as root_user_seed
from addons.base.data.report_paperformat_data import seed as paperformats_seed

import pytest
from contextlib import contextmanager

from django.db import DEFAULT_DB_ALIAS, connections
from exceptions import AccessError
from modules.loading import load_modules
from addons.base.models import IrModelData, IrModule
from orm.environments import get_transaction
from orm.utils import SUPERUSER_ID
from service.db import savepoint
from orm.environments import _discard_connection_transaction, get_transaction
from orm.environments import Environment, context_scope, env
from orm.registry import Registry, clear_cache
from tests.cursor_support import TestCursor
from tests.mocks.mail_server import MockSmtplibCase
from pytest_django.plugin import blocking_manager_key

# ─── Pruebas que dependen del árbol de referencia ───────────────────────────
# El criterio y el conteo viven en ``tests/fixtures/reference_tree.py``; estos
# hooks sólo delegan, para que pytest los registre en este conftest.


def pytest_configure(config):
    reference_tree.pytest_configure(config)


def pytest_collection_modifyitems(config, items):
    reference_tree.pytest_collection_modifyitems(config, items)


# ``tryfirst``: bajo ``CONTRACT_REFERENCE_REQUIRED=1`` la ausencia de la
# referencia tiene que fallar ANTES de que el plugin ``skipping`` evalúe los
# ``skipif`` propios de cada módulo, que si no la convierten en omisión.
@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    reference_tree.pytest_runtest_setup(item)


# ─── PostgreSQL keepalive (ADR-028) ──────────────────────────────────────────
# Gate de SESION, no fixture por test. La diferencia no es de estilo: el
# keepalive de MariaDB que esto reemplaza era ``autouse`` y costaba 34,05 s por
# test (H-API-384). ``pg_isready`` cuesta ~30 ms — barato una vez, 90 s si se
# pregunta 2 996 veces lo mismo.
#
# Por que existe aunque la suite no lo pidiera: se corrio entera (2 996 passed
# en 541 s) y el cluster no cayo, asi que no hay evidencia de que el modo de
# fallo de MariaDB se reproduzca. Se implementa por directiva del ejecutor
# (2026-08-11) como precondicion explicita: sin el, un cluster caido produce
# 2 996 OperationalError cripticos en vez de un mensaje.
#
# Binarios: ver `docs: .../analisis-superficie-de-binarios-postgresql.rst`.
# En Debian se opera por CLUSTER — `postgres`/`pg_ctl`/`initdb` no estan en
# PATH a proposito porque son ambiguos con varias versiones instaladas.
_PG_PROBE_TIMEOUT = '3'      # segundos; el propio --timeout de pg_isready
_PG_START_RETRIES = 10       # reintentos tras pedir el arranque del cluster


def _pg_target():
    """(host, port) del servidor de QA. En libpq el socket ES el host."""
    host = os.environ.get('DB_QA_SOCKET') or os.environ.get('DB_QA_HOST') or ''
    port = os.environ.get('DB_QA_PORT') or ''
    return host, port


def _pg_probe():
    """Exit code de ``pg_isready``, o None si el binario no esta.

    0 acepta · 1 rechaza (arrancando/recuperando) · 2 no responde · 3 params.
    Los cuatro estados se conservan: "arrancando" se espera, "caido" se
    arranca, y tratarlos igual es el defecto que esta funcion evita.
    """
    if shutil.which('pg_isready') is None:
        return None
    host, port = _pg_target()
    cmd = ['pg_isready', '-q', '-t', _PG_PROBE_TIMEOUT]
    if host:
        cmd += ['-h', host]
    if port:
        cmd += ['-p', port]
    return subprocess.run(cmd, capture_output=True).returncode


def _pg_clusters():
    """[(version, nombre, estado)] segun ``pg_lsclusters``.

    Vacio si no esta.
    """
    if shutil.which('pg_lsclusters') is None:
        return []
    out = subprocess.run(
        ['pg_lsclusters', '--no-header'], capture_output=True, text=True,
    )
    rows = []
    for line in out.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 4:
            rows.append((parts[0], parts[1], parts[3]))
    return rows


def _pg_try_start():
    """Pide el arranque de los clusters caidos y espera a que acepten.

    Usa ``pg_ctlcluster`` —no ``pg_ctl``— porque en Debian el arranque toma
    version y nombre explicitos. Devuelve True si el servidor acepta al final.
    """
    if shutil.which('pg_ctlcluster') is None:
        return False
    started = False
    for version, name, state in _pg_clusters():
        if state != 'online':
            subprocess.run(
                ['pg_ctlcluster', version, name, 'start'],
                capture_output=True,
            )
            started = True
    if not started:
        return False
    for _ in range(_PG_START_RETRIES):
        # pg_isready ya bloquea hasta --timeout: la espera la pone el, no un
        # sleep nuestro. Un `sleep` incondicional aqui seria H-API-384 otra
        # vez.
        if _pg_probe() == 0:
            return True
    return False


def pytest_sessionstart(session):
    """Precondicion de sesion: el servidor responde, o la suite no arranca.

    Es un HOOK, no un fixture, y la diferencia se midio: como fixture
    ``scope='session', autouse=True`` NO dispara a tiempo — ``django_db_setup``
    de pytest-django es tambien de sesion y corrio antes, asi que con el
    servidor inalcanzable la suite daba **40 errores** de conexion en vez del
    mensaje. ``pytest_sessionstart`` corre antes de cualquier fixture.
    """
    code = _pg_probe()

    if code is None:
        pytest.exit(
            'pg_isready no esta en PATH: falta el paquete postgresql-client.\n'
            '  sudo apt-get install -y postgresql-client',
            returncode=1,
        )

    if code == 1:
        # El servidor esta arrancando o en recuperacion: se espera, no se
        # arranca. Distinguirlo de "caido" es para lo que sirven los codigos.
        for _ in range(_PG_START_RETRIES):
            if _pg_probe() == 0:
                break

    if _pg_probe() != 0 and not _pg_try_start():
        host, port = _pg_target()
        target = f'{host or "(default)"}:{port or "(default)"}'
        pytest.exit(
            f'PostgreSQL no responde en {target} y no se pudo arrancar.\n'
            '  pg_lsclusters                     # estado de los clusters\n'
            '  sudo pg_ctlcluster 16 main start  # arranque explicito\n'
            '  tail -50 /var/log/postgresql/postgresql-16-main.log',
            returncode=1,
        )


# ─── Paths del repositorio ───────────────────────────────────────────────────
# Construidos relativos a este archivo — portables entre entornos.
_TESTS_DIR = Path(__file__).resolve().parent        # tests/
_REPO_ROOT = _TESTS_DIR.parent                      # kaupamex-api/


@pytest.fixture
def user(db):
    """Usuario basico activo (party: ResUsers + ResPartner).

    ``res.users`` delega la identidad al partner (``_inherits`` de la
    referencia, ``odoo19c: base/models/res_users.py``): el nombre humano vive
    en ``ResPartner.name``, no en la credencial. El manager crea el partner
    cuando no se le pasa uno.
    """
    User = get_user_model()
    u = User.objects.create_user(
        login='test@kaupamex.mx', password='TestPass123!',
        name='Test User',
    )
    return make_buyer(u)


@pytest.fixture
def auth_user(db):
    """Usuario independiente usado en tests de payment y sale."""
    User = get_user_model()
    u = User.objects.create_user(
        login='auth@kaupamex.mx', password='AuthPass123!',
        name='Auth User',
    )
    return make_buyer(u)


@pytest.fixture
def admin_user(db):
    """Usuario staff. is_staff ya no existe: el acceso admin es una capacidad;
    se le asigna el rol superadmin (bypass del resolver, DEC-01=B)."""
    User = get_user_model()
    u = User.objects.create_user(
        login='admin@kaupamex.mx', password='AdminPass123!',
        name='Admin User',
    )
    # ``EmployeeProfile`` no existe en la referencia: el empleado es el campo
    # ``employee`` de ``res.partner`` (odoo19c: base/models/res_partner.py).
    u.partner.employee = True
    u.partner.save(update_fields=['employee'])
    role, _ = Role.objects.get_or_create(
        code=SUPERADMIN_ROLE_CODE, defaults={'name': 'Superadministrador'},
    )
    RoleAssignment.objects.get_or_create(user=u, role=role)
    return u


@pytest.fixture
def api_client():
    """Cliente REST sin autenticar."""
    return APIClient()


@pytest.fixture
def auth_client(api_client, user):
    """Cliente REST autenticado por sesion de servidor (ADR-018).

    Tras la migracion a sesion (Opcion 3), la auth del web es la cookie de
    sesion, no JWT Bearer. ``force_login`` establece la sesion; el Bearer ya no
    lo lee el default auth (SessionAuthentication). Los tests de JWT dedicados
    (``test_jwt_endpoints``) siguen usando su propio flujo.
    """
    api_client.force_login(user)
    return api_client


@pytest.fixture
def admin_client(api_client, admin_user):
    """Cliente REST autenticado como admin por sesion de servidor."""
    api_client.force_login(admin_user)
    return api_client


@pytest.fixture
def admin_auth_client(api_client, admin_user):
    """Cliente REST autenticado como administrador por sesion de servidor."""
    api_client.force_login(admin_user)
    return api_client


@pytest.fixture(autouse=True)
def clear_rate_limit_cache():
    """
    Limpia el cache de rate limiting antes y después de cada test.
    Sin esto, los tests de login con credenciales incorrectas acumulan
    el contador de la IP 127.0.0.1 y bloquean tests subsecuentes.
    Solo limpia claves de rate limiting (prefijos login_fails: y pw_reset:).
    """

    def clear_rl():
        # Django LocMemCache no tiene método de scan — usamos cache.clear()
        # que también borra mail.outbox no (son estructuras independientes).
        # En producción con Redis se usaría cache.delete_many(pattern).
        cache.clear()

    clear_rl()
    yield
    clear_rl()


@pytest.fixture(autouse=True)
def _reset_system_parameter_cache():
    """Aísla la caché de parámetros entre tests.

    ``SystemParameter`` memoriza con ``ormcache`` en la familia ``stable`` (el
    equivalente del ``ormcache`` de Odoo). La caché es per-proceso: el
    rollback de la transacción del test revierte la FILA, pero no el valor
    ya cacheado, así que un test que escribe un parámetro se lo filtra a
    todos los siguientes.

    Se destapó al mover los ajustes del sitio a parámetros (H-API-265):
    ``test_admin_can_update_iva_rate`` fijaba ``account.iva_rate`` a 0.08 y
    seis tests de ``sale`` calculaban su IVA con ese valor. Sin el reset,
    ``sale/`` da 8 fallos tras ``config/`` y 2 en solitario.
    """
    clear_cache('stable')
    yield
    clear_cache('stable')


# ─── Catálogo de semillas restauradas (H-API-22) ─────────────────────────────
# Verificado 2026-07-28 en kaupamex_core_qa: tras re-aplicar las semillas
# (system_parameter=3, mail_message_subtype=2, base_geo_provider=2), un único
# test transaccional las dejó las tres en 0.
#
# Cada addon expone su ``data.seed()`` idempotente — el equivalente nativo del
# ``data/*.xml`` que Odoo re-aplica al actualizar el módulo, y el mismo patrón
# que ``base`` ya usaba (``_default_parameters`` + ``SystemParameter.seed()``).
# La migración importa **el mismo spec**, así que no hay dos copias que puedan
# divergir.
#
# Cubre las semillas de **configuración y catálogo** — las que producción
# siempre tiene y cuya ausencia vuelve order-dependent a los tests. NO cubre
# las data-migrations que son **portes históricos** de una sola vez (copiar
# applog a irlogging, retirar los modelos de cart, portar borradores a
# sale…): volver a ejecutarlas sería incorrecto, no una restauración.
#
# Exclusión deliberada: ``orders/0002_seed_shipping_zones``. Sembrar zonas de
# envío en cada test colisiona con los tests que crean las suyas y afirman
# conteos — el mismo choque que ya costó un CI rojo. Queda registrado como
# hallazgo aparte en vez de arrastrarlo aquí a ciegas.
# Las nueve siembras de ``ir.cron`` del arbol — ``base/0032``, ``base/0137`` y
# las siete de addon. Estaban FUERA de esta red hasta 2026-08-26: cada una es
# una data-migration sin ``seed()`` registrado aqui, asi que un solo test
# transaccional las borraba y ``django_migrations`` las seguia dando por
# aplicadas. Medido en ``kaupamex_core_qa``: ``select count(*) from ir_cron``
# devolvia **0** con las tres migraciones de ``auto_backup`` registradas, y los
# cuatro casos de ``tests/integration/auto_backup/`` fallaban por un cron que
# la suite nunca volvia a sembrar. Es H-API-22 otra vez, en la familia que su
# fixture no cubria.
_CRON_SPECS = (
    CRON_AUTOVACUUM,                  # base/0032
    CRON_RES_USERS_DELETION,          # base/0137
    CRON_BACKUP,                      # auto_backup/0003
    CRON_EMAIL_QUEUE,                 # mail/0004
    CRON_EXPIRE_VOUCHERS,             # loyalty/0002
    CRON_AUTO_CLOSE_TICKETS,          # helpdesk/0002
    CRON_SEND_ABANDONED_CART_EMAIL,   # website_sale/0002
    CRON_BASE_AUTOMATION_CHECK,       # base_automation
    CRON_EDI_NETWORK,                 # account_edi/0007
)


def _install_modules():
    """El ciclo de instalación que ``migrate`` dispara por ``post_migrate``.

    ``flush`` emite la misma señal sin ``plan`` y el receptor no la atiende,
    así que tras un test transaccional el catálogo de módulos, los XML-ID de
    modelo y los datos de los manifiestos se reponen aquí; va el último porque
    los datos de seguridad citan los grupos de ``base`` sembrados antes
    (``designs/module-install-cycle.md``, L3).
    """
    load_modules(DEFAULT_DB_ALIAS)


def _manual_payment_methods_seed():
    """Re-aplica ``account/0042``: los dos métodos manuales que
    ``account.journal`` usa como métodos por defecto de sus líneas
    (``env.ref`` falla sin ellos, como en la fuente)."""
    seed_manual_payment_methods(django_apps, DEFAULT_DB_ALIAS)


def _payment_sequence_seed():
    """Re-aplica ``account/0048``: la secuencia ``account.payment`` de la
    que sale el número de un pago (``_compute_name``)."""
    seed_payment_sequence(django_apps, DEFAULT_DB_ALIAS)


def _project_plan_seed():
    """Re-aplica ``analytic/0017``: el plan «Project» y
    ``analytic.project_plan``, sin los que ``_get_all_plans`` levanta."""
    seed_project_plan(django_apps, DEFAULT_DB_ALIAS)


def _config_parameters_seed():
    """Re-aplica ``base/0094``: ``init()`` sobre el recordset, como el
    ``post_init`` de ``base`` en la fuente."""
    env()[SystemParameter._name].sudo().init()


def _crons_seed():
    """Re-aplica las nueve siembras de cron. Idempotente por clave natural."""
    for spec in _CRON_SPECS:
        sembrar_cron_vivo(spec)


_SEEDERS = (
    _config_parameters_seed,    # base/0094 (_default_parameters)
    countries_seed,             # base/0017 (251 países + 8 agrupaciones)
    langs_seed,                 # base/0026 (93 idiomas, en_US activo)
    base_groups_seed,           # base/0027 (12 grupos + 2 privilegios)
    root_user_seed,             # base/0106 (base.user_root, uid 1)
    public_user_seed,           # base/0113 (base.public_user)
    paperformats_seed,          # base/0107 (3 formatos de papel)
    password_policy_seed,       # authz_password_policy/0001
    signup_flags_seed,          # authz_signup/0001
    totp_params_seed,           # authz_totp/0001 + 0002
    mail_subtypes_seed,         # mail/0002
    _manual_payment_methods_seed,  # account/0042 (métodos manuales)
    _payment_sequence_seed,     # account/0048 (secuencia de pagos)
    _project_plan_seed,         # analytic/0017 (plan «Project»)
    geo_providers_seed,         # base_geolocalize/0002
    install_request_template_seed,  # base_install_request/0002
    departure_reasons_seed,     # hr/0003 (3 motivos de baja maestros)
    bootstrap_company_seed,     # BOOTSTRAP_COMPANY_CODE (no-op sin declarar)
    base_rules_seed,            # base/security (record rules multi-company)
    base_acl_seed,              # base/security (ir.model.access, 23 filas)
    sale_rules_seed,            # sale/security/ir_rules
    subscription_rules_seed,    # sale_subscription/security/ir_rules
    sale_report_view_seed,      # sale/0002 (plantilla del documento)
    incoterm_extension_seed,    # sale_stock/0003 — después de la primaria
    _crons_seed,                # las nueve siembras de ir.cron
    _install_modules,           # el ciclo de instalación (post_migrate)
)


@pytest.fixture(scope='session', autouse=True)
def _sembrar_al_inicio_de_sesion(django_db_setup, django_db_blocker):
    """Re-aplica el catálogo de semillas una vez al arrancar la sesión.

    El hook de teardown repara **después** de un test transaccional, pero no
    puede reparar lo que ya estaba roto: con ``--reuse-db``, un flush de una
    sesión anterior deja el schema sin semillas y ``django_migrations`` las
    sigue dando por aplicadas, así que la sesión siguiente arranca en rojo y
    el fallo aparece lejos de su causa (una vista de reporte que "no existe").

    Medido: la plantilla ``sale.report_saleorder`` sembrada por ``sale.0002``
    desapareció del schema de QA y tres tests del motor de reportes fallaban
    desde un arranque limpio. Con esta siembra de sesión, el orden de
    ejecución —y el historial del schema reusado— dejan de importar.
    """
    with django_db_blocker.unblock():
        for seed in _SEEDERS:
            seed()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_teardown(item):
    """Re-siembra las semillas tras un test transaccional — H-API-22.

    **Por qué un hook y no un fixture.** El ``flush`` vive en el teardown del
    fixture ``db``, y ``db`` se instala *antes* que los fixtures autouse del
    conftest, así que se finaliza *después* que ellos: ningún finalizador de
    fixture puede correr después del flush. Medido: un fixture que re-sembraba
    en su teardown escribía las filas (``sp=9``) y el flush posterior las
    borraba igual (``sp=0`` en la BD). ``pytest_runtest_teardown`` envuelto
    como ``hookwrapper`` sí corre después de **todos** los finalizadores.

    La alternativa —sembrar como precondición de cada test— también funciona,
    pero paga el costo ~600 veces para arreglar algo que ocurre 14. Aquí el
    costo es cero salvo tras un transaccional.

    ``unblock()`` es necesario: en este punto pytest-django ya volvió a
    bloquear el acceso a BD. Y la escritura queda **comiteada**, porque fuera
    de la transacción del test — que es justo lo que hace falta para que
    sobreviva al resto de la sesión.
    """
    yield
    marker = item.get_closest_marker('django_db')
    if marker is None:
        return
    if not (marker.kwargs.get('transaction')
            or (marker.args and marker.args[0])):
        return
    with item.config.stash[blocking_manager_key].unblock():
        reseed(_SEEDERS)


def reseed(seeders):
    """Ejecuta ``seeders`` como lo hace la carga de datos de la fuente.

    Allí la carga corre con un entorno de superusuario explícito
    (``odoo19c: odoo/modules/loading.py:404``), así que el volcado nunca
    recurre al usuario público. Aquí, tras el ``TRUNCATE``, la transacción
    puede no tener ``default_env``: sembrar ``base.user_root`` deja campos
    sucios, su ``commit`` los vuelca, y ``base.public_user`` se repone
    después. Diseño: ``designs/reseed-default-environment.md``.
    """
    environment = Environment(DEFAULT_DB_ALIAS, SUPERUSER_ID, {})
    transaction = environment.transaction
    if transaction.default_env is None:
        # El constructor sólo lo fija al crear el entorno; si ya había uno
        # igual, lo devuelve sin tocar ``default_env``.
        transaction.default_env = environment
    for seed in seeders:
        seed()


# ─── Objetos SQL: retirados (H-DB-01) ───────────────────────────────────────
# Aquí vivía ``db_objects_setup``, que reinstalaba 3 funciones + 3 vistas + 3
# SPs desde el repo hermano ``<prefijo>-db`` cada vez que pytest-django
# recreaba el schema. Los nueve objetos se eliminaron de ``db``: la referencia
# no lleva lógica de negocio en SQL —0 ``CREATE PROCEDURE``/``FUNCTION`` en sus
# 78 ``.sql``— y declara sus vistas desde Python (``_auto = False`` +
# ``_table_query``), así que el ORM sigue siendo la fuente.
#
# El fixture no se sustituye por nada: sin objetos que instalar no hay paso que
# dar. Si vuelve a hacer falta una vista de reporte, se declara como modelo
# Python en el addon dueño, y entonces la crea la migración — no un fixture.


def matching_by_search_method(model_cls, method_name, operator, value):
    """Los registros que el método ``search=`` de un campo selecciona.

    Un campo sin columna declara su buscador con ``search='_search_x'``, y ese
    método devuelve un ``Domain`` —como la fuente—, no un ``QuerySet``: un
    dominio se compone dentro de un ``any`` y un ``QuerySet`` no. Los casos que
    quieren afirmar **qué filas** salen necesitan el paso intermedio, y es el
    mismo que da el optimizador cuando sustituye la condición: ``to_q`` contra
    el modelo.

    Está parametrizado por el nombre del método porque ya son dos las familias
    que lo necesitan —``_search_display_name`` y ``_search_full_name``— y el
    tercer campo con ``search=`` no debería traer un helper propio.
    """
    # En un ``BaseModel`` el buscador es de instancia, como en la fuente: se
    # llama sobre el recordset vacío del entorno ambiente.
    target = (env()[model_cls._name] if hasattr(model_cls, '_from_ids')
              else model_cls)
    domain = getattr(target, method_name)(operator, value)
    return model_cls.objects.filter(to_q(domain, model_cls))


def matching_by_display_name(model_cls, operator, value):
    """El caso particular de ``_search_display_name``, que es el más usado."""
    return matching_by_search_method(
        model_cls, '_search_display_name', operator, value)


@pytest.fixture(autouse=True)
def _clear_the_orm_transaction():
    """Vacía la transacción del ORM al terminar cada prueba.

    En la fuente el ``rollback`` de cada prueba llama a ``cr.clear()``, que
    delega en ``transaction.clear()`` (``odoo19c: odoo/sql_db.py:137-139``,
    ``:188-192``): la caché de campos muere con la transacción. Aquí la
    transacción del ORM cuelga de la conexión y el ``rollback`` de
    pytest-django no la toca, así que un valor calculado sobrevivía a la
    prueba: el slug de un producto con ``pk=42`` salía con el nombre de la
    prueba anterior.
    """
    before = get_transaction()
    default_env = before.default_env
    yield
    release_test_transaction(before, default_env)


def release_test_transaction(before, default_env):
    """Devuelve la transacción del ORM al estado que tenía antes de la prueba.

    El ``rollback`` de pytest-django deshace las filas de la prueba, pero la
    transacción del ORM cuelga de la conexión y sobrevive; con ella, el
    ``default_env`` que la prueba fijó. Si su usuario lo creó la prueba, la
    siguiente vuelca con un ``write_uid`` que ya no existe
    (``Transaction.flush`` vuelca como ``default_env``,
    ``odoo19c: odoo/orm/environments.py:589-598``). En la fuente cada caso
    abre su propio cursor (``odoo/tests/common.py``, ``setUpClass``), así que
    lo que el caso fija muere con él. Aquí: la transacción que la prueba creó
    se descarta, y la que ya existía recupera su ``default_env``.
    """
    current = get_transaction()
    if current is not before:
        _discard_connection_transaction()
        return
    current.clear()
    current.default_env = default_env


@pytest.fixture
def assert_raises(db):
    """≙ ``BaseCase._assertRaises``
    (``odoo19c: odoo/tests/common.py:502-524``).

    La fuente entra en ``self.env.cr.savepoint()`` —el que vacía la
    transacción del ORM al abrir (``odoo/sql_db.py:132-151``)— y, si la
    excepción esperada salta, lo deshace: la base vuelve al punto anterior y
    la transacción del ORM se limpia (``cr.clear()``), así que una escritura
    rechazada no deja cómputos pendientes ni contamina las aserciones
    siguientes. Para un ``AccessError`` limpia además antes de empezar,
    porque el vaciado deja la caché llena y ocultaría el error (``:507-512``).

    Aquí el savepoint es :func:`service.db.savepoint`. Lo que la fuente no
    necesita y aquí sí: una fila de Django guarda sus valores en la propia
    instancia, fuera de la caché del ORM; se descartan los de los registros
    que la prueba nombra para que la siguiente lectura vaya a la base.
    """
    @contextmanager
    def raises(exception, *records):
        with pytest.raises(exception) as info:
            with savepoint(connections[DEFAULT_DB_ALIAS]):
                if issubclass(exception, AccessError):
                    get_transaction().clear()
                yield info
        for record in records:
            for field in record._meta.concrete_fields:
                record.__dict__.pop(field.attname, None)
            record._state.fields_cache.clear()

    return raises


@pytest.fixture
def system_user(db):
    """``__system__``, el usuario de ``TransactionCase.env``
    (``odoo19c: odoo/tests/common.py:1192``: ``api.SUPERUSER_ID``).

    La base de pruebas no lo trae sembrado, y sin él ``env.user`` es vacío:
    todo lo que la fuente rellena con el usuario actuante —el ``author`` de
    ``test_orm.message``, por defecto ``env.user``— quedaría sin valor, y una
    restricción que lo lea (``_check_author``) rechazaría datos que allá son
    válidos.
    """
    user = get_user_model().objects.filter(pk=SUPERUSER_ID).first()
    if user is None:
        user = get_user_model().objects.create_user(
            '__system__', pk=SUPERUSER_ID, password=None)
    return user


@pytest.fixture
def empty_module_catalog(db):
    """Un catálogo de módulos vacío, dentro de la transacción de la prueba.

    ``migrate`` instala los addons de ``INSTALLED_APPS`` (``post_migrate``,
    ``designs/module-install-cycle.md``): la base de pruebas tiene sus 124
    filas en ``ir_module_module``, como una base de la referencia tiene sus
    módulos instalados. Una prueba que construye su propio catálogo
    (``base``, ``sale``…) parte de éste; el borrado arrastra dependencias y
    restricciones reflejadas, y la transacción lo deshace al terminar.

    Vaciarlo es retirar módulos instalados, que es lo que hace la
    desinstalación: corre con ``module_uninstall``, el equivalente de
    ``MODULE_UNINSTALL_FLAG``, y por eso ``_unlink_except_installed``
    (``@api.ondelete(at_uninstall=False)``,
    ``odoo19c: odoo/addons/base/models/ir_module.py:337-341``) no lo impide.

    Con las filas se van sus identificadores externos ``base.module_<nombre>``,
    que ``create`` escribe por cada módulo
    (``odoo19c: odoo/addons/base/models/ir_module.py:771-783``): la fuente los
    retira dentro de ``unlink``
    (``odoo19c: odoo/orm/models.py:4240-4248``). El ``unlink`` del puerto aún
    no lo hace —``designs/unlink-dangling-references.md``—, así que el borrado
    los retira aquí; sin ello, el catálogo que la prueba construya choca con
    ``ir_model_data_module_name_uniq``.
    """
    with context_scope(module_uninstall=True):
        IrModule.objects.all().delete()
        IrModelData.objects.filter(model='ir.module.module').delete()


#: El ``Registry.cursor`` del núcleo, para las pruebas que ejercen la conexión
#: propia del cursor real fuera del modo de pruebas.
REAL_REGISTRY_CURSOR = Registry.cursor


@pytest.fixture(autouse=True)
def _test_mode_registry_cursor(monkeypatch):
    """Durante la prueba, ``Registry.cursor()`` devuelve un ``TestCursor``.

    ≙ ``odoo19c: odoo/tests/common.py:800-806``: la fuente sustituye
    ``registry.cursor`` mientras corre la prueba, para que lo que una unidad
    de trabajo confirma lo deshaga la prueba y no escape a la base. El cursor
    real abre una conexión propia (``sql_db.Cursor``), que un ``TestCase`` de
    Django rechaza y que confirmaría fuera de la transacción de la prueba.
    """
    monkeypatch.setattr(
        Registry, 'cursor',
        lambda self, readonly=False: TestCursor(self._alias(), readonly))


@contextmanager
def preserved_registries():
    """Vacía ``Registry.registries`` durante el bloque y lo restaura después.

    Las pruebas del ciclo de vida del registro parten del mapa vacío. Sin
    restaurarlo, la prueba siguiente del mismo worker reconstruía el registro
    de ``default`` —con su volcado en un cursor propio, como
    ``load_modules`` de la fuente—, aunque no tuviera acceso a la base.
    """
    saved = {name: Registry.registries[name]
             for name in list(Registry.registries)}
    Registry.delete_all()
    try:
        yield
    finally:
        Registry.delete_all()
        for name, registry in saved.items():
            Registry.registries[name] = registry


@pytest.fixture
def registries_preserved():
    """:func:`preserved_registries` como fixture, para los módulos de prueba
    que no lo importan."""
    with preserved_registries():
        yield


@pytest.fixture
def mock_smtplib_connection():
    """El correo de la prueba, capturado al nivel de ``smtplib``.

    ≙ ``MockSmtplibCase.mock_smtplib_connection``
    (``odoo19c: odoo/addons/base/tests/common.py:383-451``). Devuelve el
    caso; ``.emails`` lista lo que ``send_email`` entregó a la sesión.
    """
    case = MockSmtplibCase()
    with case.mock_smtplib_connection():
        yield case
