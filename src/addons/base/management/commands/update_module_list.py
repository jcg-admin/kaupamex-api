"""Refresca metadata del catálogo técnico en una base explícita.

El recorrido es ``IrModule.update_list`` (≙ ``odoo19c:
odoo/addons/base/models/ir_module.py:785-821``): este comando no lo
reimplementa, lo invoca bajo un ``Environment`` ligado al alias pedido.
Lo que añade es superficie de operación del Consumer: ``--database``,
``--dry-run``, la validación de rutas de categoría, el informe con su
denominador y las dos columnas que sirve el contrato HTTP (``version`` y
``category_path``), que la fuente no almacena.
Diseño: ``designs/update-module-list-delegates.md``.
"""

from django.core.management.base import CommandError
from django.db import DEFAULT_DB_ALIAS, connections, transaction

from addons.authz.declaration import MANIFEST_FILE
from addons.base.management.unit_of_work import UnitOfWorkCommand
from addons.base.models import IrModule
from modules import ModuleGraph
from modules.db import validate_category_paths
from modules.module import ADDONS_PATHS, Manifest, get_modules
from orm.environments import Environment
from orm.utils import SUPERUSER_ID


class Command(UnitOfWorkCommand):
    help = 'Actualiza el catálogo técnico de addons desde sus __manifest__.py.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--database',
            default=DEFAULT_DB_ALIAS,
            help='Alias registrado cuyo catálogo se actualizará.',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Reporta lo que haría sin escribir en la base.',
        )

    def handle(self, *args, **options):
        using = options['database']
        if using not in connections:
            raise CommandError(f'Unknown database alias: {using}')
        with transaction.atomic(using=using):
            self._refresh(using, options['dry_run'])
            if options['dry_run']:
                # El recorrido es el de escritura; el ensayo lo revierte
                # entero, así que los conteos son los reales.
                transaction.set_rollback(True, using=using)
        return None

    def _refresh(self, using, dry_run):
        stored = {
            module.name: module
            for module in IrModule.objects.using(using).select_for_update()
        }
        installed = {
            name
            for name, row in stored.items()
            if row.state == IrModule.STATE_INSTALLED
        }
        manifests = {
            manifest.name: manifest
            for manifest in Manifest.all_addon_manifests()
        }
        without_manifest = sorted(set(get_modules()) - set(manifests))

        paths = {name: row.category_path for name, row in stored.items()}
        paths.update({
            name: manifest.get('category', 'Uncategorized')
            for name, manifest in manifests.items()
        })
        validate_category_paths(paths.values())

        with Environment(using, SUPERUSER_ID, {}) as env:
            updated, added = env['ir.module.module'].update_list()
            self._sync_catalogue_columns(manifests, using=using)
            env.flush_all()

        self._report(added, updated, without_manifest, dry_run)
        self._report_auto_install_gaps(installed)

    def _sync_catalogue_columns(self, manifests, *, using):
        """``version`` y ``category_path``: columnas del contrato HTTP
        (``controllers/module_catalogue.py``) que la fuente no almacena.

        ``version`` es la versión del manifiesto, la que la fuente calcula en
        ``installed_version`` (``odoo19c: ir_module.py:212-215``);
        ``category_path`` es la ruta cruda del manifiesto.
        """
        for row in IrModule.objects.using(using).filter(
                name__in=list(manifests)):
            manifest = manifests[row.name]
            values = {
                'version': manifest.version,
                'category_path': manifest.get('category', 'Uncategorized'),
            }
            changed = [k for k, v in values.items() if getattr(row, k) != v]
            if changed:
                for key in changed:
                    setattr(row, key, values[key])
                row.save(using=using, update_fields=[*changed, 'write_date'])

    def _report_auto_install_gaps(self, installed):
        """
        Reporta candidatos usando el estado persistido de la base seleccionada.

        El alcance es el conjunto descubierto con manifiesto; el reporte no
        instala candidatos ni representa disponibilidad de clases Python.
        """
        modules = sorted(get_modules())
        graph = ModuleGraph()
        graph.extend(modules)
        visible = [name for name in modules if graph[name].manifest]
        missing = graph.auto_installable(installed)

        alcance = (
            f'alcance medido: {len(visible)} addon(s) con manifest '
            f'de {len(modules)} en el árbol'
        )

        if not missing:
            self.stdout.write(
                self.style.SUCCESS(
                    f'auto_install coherente: 0 pendientes ({alcance}).'
                )
            )
            return

        self.stdout.write(
            self.style.WARNING(
                f'{len(missing)} addon(s) declaran auto_install, tienen sus'
                ' dependencias presentes y NO están instalados en esta base'
                f' ({alcance}):'
            )
        )
        for name in missing:
            depends = ', '.join(graph[name].depends) or '—'
            self.stdout.write(f'  {name}  (depends: {depends})')

    def _report(self, added, updated, without_manifest, dry_run):
        """
        El conteo va con su denominador — sin él, dos instrumentos mienten
        igual.

        ``h-api-649``: la salida decía ``1 añadidos`` y, dos líneas abajo,
        ``94 addon(s) … en el árbol``. Las dos cifras eran correctas y medían
        universos distintos; nada en el reporte lo delataba.
        """
        prefix = '[dry-run] ' if dry_run else ''
        alcance = ', '.join(
            str(root) for root in ADDONS_PATHS if root.is_dir()
        )
        self.stdout.write(
            self.style.SUCCESS(
                f'{prefix}Catálogo técnico: {added} añadidos,'
                f' {updated} actualizados (alcance medido:'
                f' {len(get_modules())} addon(s) en {alcance}).'
            )
        )
        if without_manifest:
            self.stdout.write(
                self.style.WARNING(
                    f'{len(without_manifest)} addon(s) sin {MANIFEST_FILE} —'
                    ' no entran al catálogo:'
                )
            )
            self.stdout.write('  ' + ', '.join(without_manifest))
