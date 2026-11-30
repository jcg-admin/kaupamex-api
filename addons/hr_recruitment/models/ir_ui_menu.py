"""``ir.ui.menu`` — menús vetados según el rol de reclutamiento (Odoo
``hr_recruitment``).

Adaptación de Odoo ``hr_recruitment/models/ir_ui_menu.py``
(``odoo-tools@622ddc2a``, ``odoo19c:``, LGPL-3, 22 líneas) — atribución y
aviso de licencia preservados (DEC-KX-03). Porte completo (formal) — 1 de 1
símbolo, con la mitad de dato BLOQUEADA (ver divergencia 2).

``_inherit`` lo expresa ``extend_model``; par de Django porque
``base.IrUiMenu`` no declara ``_name`` — mismo patrón que
``hr/models/ir_ui_menu.py``.

Divergencias declaradas
==========================

1. **``self.env.user`` y ``super()`` como en la fuente** — mismo criterio
   que ``hr/models/ir_ui_menu.py::_load_menus_blacklist``.
2. **``env.ref('hr_recruitment.menu_hr_job_position')``/
   ``…menu_hr_job_position_interviewer`` → búsqueda por ``key``** — el
   campo ``key`` de ``base.IrUiMenu`` cumple el papel del xmlid. Sin las
   filas sembradas (data, no esquema), la rama simplemente no aplica.
"""

from addons.hr.models.ir_ui_menu import _menu_by_key
from orm.method_chain import chain_method, extend_list
from orm.model_classes import extend_model


def _load_menus_blacklist(self):
    """≙ ``_load_menus_blacklist`` (``odoo19c: hr_recruitment/models/
    ir_ui_menu.py:9-22``) — se suma al veto de ``hr`` (menú de empleados)
    con el propio de reclutamiento."""
    res = []
    user = self.env.user
    is_interviewer = user is not None and user.has_group(
        'hr_recruitment.group_hr_recruitment_interviewer')
    if not is_interviewer and (
            job_menu := _menu_by_key(self, 'hr.menu_view_hr_job')):
        res.append(job_menu.id)
    elif (
        is_interviewer
        and not user.has_group(
            'hr_recruitment.group_hr_recruitment_user')
        and (pos_menu := _menu_by_key(
            self, 'hr_recruitment.menu_hr_job_position'))
    ):
        res.append(pos_menu.id)
    elif int_menu := _menu_by_key(
            self, 'hr_recruitment.menu_hr_job_position_interviewer'):
        res.append(int_menu.id)
    return res


def _wire(model):
    """≙ ``res = super()._load_menus_blacklist(); res.append(...)`` — la
    referencia SIEMPRE combina (nunca releva); ``extend_model.metodos`` usa
    relevo por defecto, así que aquí se llama a ``chain_method`` directo
    con ``combine=extend_list`` desde ``luego=``."""
    chain_method(
        model,
        '_load_menus_blacklist',
        _load_menus_blacklist,
        combine=extend_list,
    )


def apply_hr_recruitment_ir_ui_menu_extensions():
    """Cuelga sobre ``ir.ui.menu`` lo que ``hr_recruitment`` le añade — ≙
    ``_inherit``. Combina (no releva) con el veto de ``hr`` ya instalado:
    ambos vetos se suman, igual que la fuente."""
    extend_model('base', 'IrUiMenu', luego=_wire)
