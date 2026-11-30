"""``account.custom_templates_facturx_list`` en el render de PDF.

≙ ``odoo19c: addons/account_edi_ubl_cii/models/ir_actions_report.py:9-30``:
la lista se lee con ``self.env['ir.config_parameter'].sudo().get_param``
y sólo un reporte nombrado en ella, con una sola factura, entra al flujo
Factur-X. Diseño: ``designs/basemodel-adoption-ir-config-parameter.md``.

*Métrica:* qué reportes consulta el cuerpo y si devuelve los flujos de la
previa sin tocarlos.
*Ciega a:* el embebido de Factur-X, bloqueado en ``account_move_send``.
"""

from types import SimpleNamespace

import pytest

from addons.account_edi_ubl_cii.models.ir_actions_report import (
    CUSTOM_TEMPLATES_PARAM,
    _render_qweb_pdf_prepare_streams,
)
from orm.environments import env

pytestmark = pytest.mark.django_db


class _Report:
    def __init__(self, name):
        self.asked = []
        self._name = name

    def _get_report(self, report_ref):
        self.asked.append(report_ref)
        return SimpleNamespace(report_name=self._name)


def _previous(streams):
    return lambda report_ref, data, res_ids=None: streams


def test_a_report_outside_the_list_keeps_its_streams():
    env()['ir.config_parameter'].sudo().set_param(
        CUSTOM_TEMPLATES_PARAM, 'module.listed, other.listed')
    streams = {7: {'stream': object()}}
    report = _Report('module.not_listed')
    out = _render_qweb_pdf_prepare_streams(
        report, _previous(streams), 'ref', {}, res_ids=[7])
    assert out is streams
    assert report.asked == ['ref']


def test_without_the_parameter_no_report_is_listed():
    env()['ir.config_parameter'].sudo().set_param(
        CUSTOM_TEMPLATES_PARAM, False)
    streams = {7: {'stream': object()}}
    report = _Report('module.any_report')
    out = _render_qweb_pdf_prepare_streams(
        report, _previous(streams), 'ref', {}, res_ids=[7])
    assert out is streams
