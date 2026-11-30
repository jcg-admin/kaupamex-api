"""Extensión de ``ir.ui.menu`` — menús vetados según el rol de RR.HH.

Adaptación de Odoo hr/models/ir_ui_menu.py (odoo-tools@622ddc2a, odoo19c:,
LGPL-3, 19 líneas) — atribución y aviso de licencia preservados (DEC-KX-03).

Porte símbolo por símbolo — 1 de 1
===================================

.. list-table::
   :header-rows: 1

   * - Símbolo (línea)
     - Estado
     - Forma aquí
   * - ``_load_menus_blacklist`` (``:9-19``)
     - portado (una rama BLOQUEADA, ver abajo)
     - ``extend_model('base', 'IrUiMenu', metodos=…)``; nombre **verbatim**,
       encadenado con ``extend_list``

``_inherit`` lo expresa ``extend_model``; par de Django porque
``base.IrUiMenu`` no declara ``_name``.

Divergencias y bloqueos declarados
===================================

1. **``self.env.user`` y ``super()`` como en la fuente** — ``ir.ui.menu``
   es ``BaseModel``; el veto se suma al de la base con ``extend_list``.
2. **``env.ref('hr.menu_hr_employee')`` → búsqueda por ``key``** — el campo
   ``key`` de ``base.IrUiMenu`` "cumple el papel del xmlid de Odoo" (su
   propio ``help_text``); ``raise_if_not_found=False`` ≙ ``.first()``.
3. **``has_group('hr.group_hr_user')``** — ``base.ResUsers.has_group``
   existe (``src/addons/base/models/res_users.py:518``) y resuelve contra
   ``authz``; el external id de la referencia se pasa verbatim. Que el grupo
   ``hr.group_hr_user`` exista como fila sembrada es data, no esquema — sin
   la fila, ``has_group`` devuelve ``False`` y la rama simplemente no
   aplica.
4. **BLOQUEADO — la rama del gerente de departamento.** La referencia
   pregunta si el usuario es gerente (``hr.department.manager_id``);
   ``hr.HrDepartment`` de este árbol tiene ese campo **DEFERIDO** (su
   propio docstring: "manager / member_ids — requieren hr.employee"; el
   empleado ya existe pero la columna sigue sin declararse). Efecto: nadie
   es gerente, así que el menú kanban de departamentos se veta siempre que
   el usuario no sea de RR.HH. — el mismo resultado que daría la referencia
   con cero gerentes. Sucesor: la migración aditiva de
   ``HrDepartment.manager`` (tarea **#524**, reconexión hr ↔ hr.employee).
5. **Consumidor cableado.** ``ir.ui.menu.load_menus`` y ``load_menus_tree``
   descuentan la lista negra antes de filtrar por visibilidad, como la
   fuente (``base/models/ir_ui_menu.py:237-241``).
"""

from orm.method_chain import chain_method, extend_list
from orm.model_classes import extend_model


def _menu_by_key(menus, key):
    """≙ ``self.env.ref(key, raise_if_not_found=False)`` para un menú:
    ``key`` hace aquí de xmlid. Como ``env.ref``, no comprueba el acceso
    del usuario; vacío si la fila no existe."""
    return menus.sudo().search([('key', '=', key)], limit=1)


def _load_menus_blacklist(self):
    """Ids de menú vetados para el usuario del entorno — ≙
    ``_load_menus_blacklist`` (``odoo19c: hr/models/ir_ui_menu.py:9-19``).

    Un usuario de RR.HH. no ve el menú simplificado de empleados; un usuario
    que no es gerente de ningún departamento no ve el kanban de
    departamentos. Lo que devuelve se suma al ``super()`` (``extend_list``).
    """
    res = []
    user = self.env.user
    if user is not None and user.has_group('hr.group_hr_user') and (
            emp_menu := _menu_by_key(self, 'hr.menu_hr_employee')):
        res.append(emp_menu.id)
    else:
        # BLOQUEADO por ``hr.HrDepartment.manager`` (columna deferida):
        # sin ella nadie es gerente, así que ``is_department_manager`` es
        # ``False`` por vacuidad — ver la divergencia 4 del docstring.
        is_department_manager = False
        if not is_department_manager and (
                dep_menu := _menu_by_key(
                    self, 'hr.menu_hr_department_kanban')):
            res.append(dep_menu.id)
    return res


def _wire(model):
    """≙ ``res = super()._load_menus_blacklist(); res.append(...)``: la
    fuente combina con el veto de la base."""
    chain_method(model, '_load_menus_blacklist', _load_menus_blacklist,
                 combine=extend_list)


def apply_hr_ir_ui_menu_extensions():
    """Cuelga sobre ``ir.ui.menu`` lo que ``hr`` le añade — ≙ ``_inherit``."""
    extend_model('base', 'IrUiMenu', luego=_wire)
