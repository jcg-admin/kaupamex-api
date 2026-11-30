"""Contrato de ``SystemParameter`` (L2 global) — portación fiel de Odoo
``ir.config_parameter``.

Diseño: ``analisis-estrategia-configuracion-capas`` (L2). Portación +
hallazgos:
``implementar-systemparameter-l2`` /
``hallazgos-implementar-systemparameter-l2``. Cada test verifica un
comportamiento del original Odoo
(``ir_config_parameter.py`` v19/v18, arquitectura idéntica): get/set, borrado
por valor None, quirk ``or default``, caché + invalidación, protección de
claves
sembradas (dict ``_default_parameters``, NO columna ``is_system``), y ``seed``
idempotente.
"""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from addons.base.models import (
    _default_parameters,
    SystemParameter,
)
from orm import registry
from orm.environments import env

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _seed_defaults(db):
    # Reseed idempotente de las claves de ``_default_parameters``: un test
    # ``transaction=True`` previo (p.ej. el de aislamiento multi-DB SOL-091)
    # hace ``flush`` de ``system_parameter`` sin re-correr la data-migration,
    # dejando las filas sembradas ausentes para los tests que siguen. Restaura
    # el estado que la migración 0002/0003 garantiza en producción, para que
    # estos tests no dependan del orden de ejecución.
    env()['ir.config_parameter'].sudo().seed()


def _param(key):
    """El registro de ``key`` en un entorno ``sudo``, como lo trata la
    fuente: su ACL sólo admite ``group_system``."""
    params = env()['ir.config_parameter'].sudo()
    return params.browse(
        SystemParameter.objects.get(key=key).pk).with_env(params.env)


@pytest.fixture(autouse=True)
def _clear_param_cache():
    """La memorización es de proceso (``ormcache``, familia ``stable``); se
    vacía entre tests para aislarlos."""
    registry.clear_cache('stable')
    yield
    registry.clear_cache('stable')


class TestGetSetParam:
    def test_get_missing_returns_default(self):
        assert env()['ir.config_parameter'].sudo().get_param(
            'no.existe') is False
        assert env()['ir.config_parameter'].sudo().get_param(
            'no.existe', 'fallback') == 'fallback'

    def test_set_creates_and_get_returns(self):
        # Una clave que no siembra ``_default_parameters``: ``web.base.url``
        # sí.
        prev = env()['ir.config_parameter'].sudo().set_param(
            'probe.new_key', 'http://x')
        assert prev is False  # no existía: la fuente devuelve False
        assert env()['ir.config_parameter'].sudo().get_param(
            'probe.new_key') == 'http://x'
        assert SystemParameter.objects.filter(key='probe.new_key').count() == 1

    def test_set_existing_returns_old_and_updates(self):
        env()['ir.config_parameter'].sudo().set_param('k', 'v1')
        old = env()['ir.config_parameter'].sudo().set_param('k', 'v2')
        assert old == 'v1'
        assert env()['ir.config_parameter'].sudo().get_param('k') == 'v2'

    def test_set_same_value_is_noop_but_returns_old(self):
        env()['ir.config_parameter'].sudo().set_param('k', 'v1')
        old = env()['ir.config_parameter'].sudo().set_param('k', 'v1')
        assert old == 'v1'
        assert SystemParameter.objects.get(key='k').value == 'v1'

    def test_set_none_deletes_existing(self):
        env()['ir.config_parameter'].sudo().set_param('k', 'v1')
        old = env()['ir.config_parameter'].sudo().set_param('k', None)
        assert old == 'v1'
        assert not SystemParameter.objects.filter(key='k').exists()

    def test_set_none_on_missing_is_noop(self):
        assert env()['ir.config_parameter'].sudo().set_param(
            'nope', None) is False
        assert not SystemParameter.objects.filter(key='nope').exists()

    def test_value_is_coerced_to_str(self):
        # Odoo Text field coacciona; el puerto usa str(value).
        env()['ir.config_parameter'].sudo().set_param('n', 900)
        assert env()['ir.config_parameter'].sudo().get_param('n') == '900'

    def test_or_default_quirk_empty_value_returns_default(self):
        # Fiel a Odoo (H-CFG-IMPL-03): ``_get_param(key) or default`` -> un
        # valor almacenado falsy (cadena vacía) devuelve el default.
        SystemParameter.objects.create(key='empty', value='')
        assert env()['ir.config_parameter'].sudo().get_param(
            'empty', 'D') == 'D'


class TestCache:
    def test_get_param_populates_cache(self):
        env()['ir.config_parameter'].sudo().set_param('k', 'v')
        registry.clear_cache('stable')
        key = (
            'ir.config_parameter',
            SystemParameter._get_param.__cache__.method,
            'k',
        )
        assert key not in registry.cache_of('stable').snapshot
        env()['ir.config_parameter'].sudo().get_param('k')
        assert registry.cache_of('stable')[key] == 'v'

    def test_cache_hit_avoids_query(self, django_assert_num_queries):
        env()['ir.config_parameter'].sudo().set_param('k', 'v')
        env()['ir.config_parameter'].sudo().get_param('k')  # llena la caché
        with django_assert_num_queries(0):
            assert env()['ir.config_parameter'].sudo().get_param('k') == 'v'

    def test_set_param_invalidates_cache(self):
        env()['ir.config_parameter'].sudo().set_param('k', 'v1')
        assert env()['ir.config_parameter'].sudo().get_param(
            'k') == 'v1'  # cachea v1
        env()['ir.config_parameter'].sudo().set_param('k', 'v2')
        assert env()['ir.config_parameter'].sudo().get_param(
            'k') == 'v2'  # caché invalidada

    def test_delete_invalidates_cache(self):
        env()['ir.config_parameter'].sudo().set_param('k', 'v1')
        assert env()['ir.config_parameter'].sudo().get_param('k') == 'v1'
        env()['ir.config_parameter'].sudo().set_param('k', None)  # delete
        assert env()['ir.config_parameter'].sudo().get_param('k') is False


class TestProtectedKeys:
    def test_default_parameters_dict_is_source_of_truth(self):
        # H-CFG-IMPL-01: la protección viene del dict, NO de una columna
        # ``is_system`` (Odoo no la tiene).
        assert not hasattr(SystemParameter, 'is_system')
        assert 'database.uuid' in _default_parameters

    def test_cannot_delete_protected_key(self):
        # 'database.uuid' ya existe: lo sembró la migración de datos
        # (Odoo init,
        # defaults al crear la BD). No se re-crea.
        # ≙ ``unlink_default_parameters`` (``:122-125``), por ``unlink``.
        p = _param('database.uuid')
        with pytest.raises(ValidationError):
            p.unlink()
        assert SystemParameter.objects.filter(key='database.uuid').exists()

    def test_cannot_rename_protected_key(self):
        # ≙ ``write`` (``:110-116``).
        with pytest.raises(ValidationError):
            _param('database.uuid').write({'key': 'database.renamed'})

    def test_can_edit_value_of_protected_key(self):
        # El operador L0 puede cambiar el VALOR, no la clave (Odoo write sólo
        # bloquea el rename de 'key').
        p = SystemParameter.objects.get(key='database.uuid')
        p.value = 'edited-value'
        p.save()
        assert (
            SystemParameter.objects.get(key='database.uuid').value
            == 'edited-value'
        )

    def test_can_delete_non_protected_key(self):
        SystemParameter.objects.create(key='free.key', value='v')
        _param('free.key').unlink()
        assert not SystemParameter.objects.filter(key='free.key').exists()


class TestSeed:
    def test_seed_creates_defaults(self):
        env()['ir.config_parameter'].sudo().seed()
        for key in _default_parameters:
            assert SystemParameter.objects.filter(key=key).exists()

    def test_seed_is_idempotent(self):
        env()['ir.config_parameter'].sudo().seed()
        uuid_before = env()['ir.config_parameter'].sudo().get_param(
            'database.uuid')
        registry.clear_cache('stable')
        # segunda pasada no sobreescribe
        env()['ir.config_parameter'].sudo().seed()
        assert env()['ir.config_parameter'].sudo().get_param(
            'database.uuid') == uuid_before

    def test_seed_force_overrides(self):
        env()['ir.config_parameter'].sudo().seed()
        before = env()['ir.config_parameter'].sudo().get_param('database.uuid')
        registry.clear_cache('stable')
        env()['ir.config_parameter'].sudo().seed(force=True)
        assert env()['ir.config_parameter'].sudo().get_param(
            'database.uuid') != before


class TestBusinessKeysL2:
    """Claves de negocio migradas de ``config.settings.base`` (slice 2,
    H-API-CFG-01/02, :ref:`hallazgos-estrategia-configuracion-kaupamex`).
    Sembradas por ``addons.base`` migration ``0003_seed_business_keys``
    (idéntico patrón idempotente que ``0002``, ver
    ``_default_parameters``)."""

    def test_authz_reauth_ttl_seeded_with_previous_default(self):
        # Preserva el valor operativo del viejo AUTHZ_REAUTH_TTL default=900.
        assert env()['ir.config_parameter'].sudo().get_param(
            'authz.reauth_ttl') == '900'

    def test_backup_alert_email_seeded_without_stale_domain(self):
        # El viejo default cableaba 'admin@practicayoruba.com' (stale tras el
        # rename L0 a Kaupamex, SOL-087). El nuevo default no debe repetirlo.
        value = env()['ir.config_parameter'].sudo().get_param(
            'backup.alert_email')
        assert value is not None
        assert value.endswith('@kaupamex.com')

    def test_business_keys_are_protected_like_the_original_defaults(self):
        # Al estar en _default_parameters, el operador L0 puede editar el
        # VALOR pero no borrar/renombrar la clave (mismo guard que
        # database.uuid, H-CFG-IMPL-01).
        with pytest.raises(ValidationError):
            _param('authz.reauth_ttl').unlink()
        assert SystemParameter.objects.filter(key='authz.reauth_ttl').exists()

    def test_seed_of_business_keys_is_idempotent(self):
        ttl_before = env()['ir.config_parameter'].sudo().get_param(
            'authz.reauth_ttl')
        email_before = env()['ir.config_parameter'].sudo().get_param(
            'backup.alert_email')
        registry.clear_cache('stable')
        # sin force: no debe sobreescribir lo existente
        env()['ir.config_parameter'].sudo().seed()
        assert env()['ir.config_parameter'].sudo().get_param(
            'authz.reauth_ttl') == ttl_before
        assert env()['ir.config_parameter'].sudo().get_param(
            'backup.alert_email') == email_before


class TestMeta:
    def test_ordering_by_key(self):
        # Filtrado a las claves del test: la BD trae los defaults sembrados por
        # la migración (database.secret/uuid), fuera de este subconjunto.
        SystemParameter.objects.create(key='zzz.b', value='1')
        SystemParameter.objects.create(key='zzz.a', value='2')
        subset = SystemParameter.objects.filter(
            key__in=['zzz.a', 'zzz.b']
        ).values_list('key', flat=True)
        assert list(subset) == ['zzz.a', 'zzz.b']

    def test_key_is_unique(self):
        SystemParameter.objects.create(key='dup', value='1')
        with pytest.raises(IntegrityError):
            SystemParameter.objects.create(key='dup', value='2')

    def test_display_name_is_the_key(self):
        # ``_rec_name = 'key'`` (``:32``): la etiqueta del registro es su
        # clave.
        SystemParameter.objects.create(key='x', value='y')
        assert _param('x').display_name == 'x'
