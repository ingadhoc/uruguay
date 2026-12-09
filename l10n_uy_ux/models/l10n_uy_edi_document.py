import logging

import odoo.tools as tools
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import safe_eval
from odoo.tools.zeep import Settings
from odoo.tools.zeep.wsse.username import UsernameToken
from requests.exceptions import ConnectionError, HTTPError, Timeout

try:
    from odoo.addons.saas_client.feature_flag import flag
except ImportError:

    def flag(name, variant):
        return lambda fn: fn


_logger = logging.getLogger(__name__)

FAST_UCFE_FLAG = "l10n_uy_ux_fast_ucfe"


class L10nUyEdiDocument(models.Model):
    _inherit = "l10n_uy_edi.document"

    connection_error = fields.Boolean(
        "Uruware Connection Failed",
        copy=False,
        readonly=True,
        help="The last call to Uruware failed on transport (timeout, connection reset, HTTP error). We do not know"
        " whether the CFE reached DGI, so it must not be sent again until its state is queried successfully.",
    )

    l10n_latam_document_type_id = fields.Many2one(
        "l10n_latam.document.type",
        "Document Type",
        related=False,
        compute="_compute_from_origin",
    )
    l10n_latam_document_number = fields.Char(related=False, compute="_compute_from_origin")
    company_id = fields.Many2one("res.company", related=False, compute="_compute_from_origin")
    partner_id = fields.Many2one("res.partner", related=False, compute="_compute_from_origin")

    def _get_origin_record(self):
        self.ensure_one()
        if self.move_id:
            return self.move_id
        if hasattr(self, "picking_id") and self.picking_id:
            return self.picking_id
        return False

    def _compute_from_origin(self):
        for res in self:
            origin = res._get_origin_record()
            res.l10n_latam_document_number = origin.l10n_latam_document_number
            res.l10n_latam_document_type_id = origin.l10n_latam_document_type_id
            res.company_id = origin.company_id
            res.partner_id = origin.partner_id

    @api.depends("l10n_latam_document_type_id", "l10n_latam_document_number")
    def _compute_display_name(self):
        """Before the edi documents where only moves, now we can have pickings and make relation between them, so
        better to show the doc type to easily identify the document

        Display nam: DocumentType prefix + CFE Number (Serie + Number)"""
        super()._compute_display_name()
        for cfe in self.filtered(lambda x: x.l10n_latam_document_number and x.l10n_latam_document_type_id):
            cfe.display_name = "%s %s" % (
                cfe.l10n_latam_document_type_id.doc_code_prefix,
                cfe.l10n_latam_document_number,
            )

    # Methods extend for l10n_uy_edi

    @api.model
    def _process_response(self, soap_response, errors):
        # EXTEND l10n_uy_edi
        """Flag a transport failure. It is the only way the call reaches this point with errors and no response
        at all: missing credentials return before, and anything the provider answered brings a response."""
        res = super()._process_response(soap_response, errors)
        if errors and soap_response is None:
            res["connection_error"] = True
        return res

    def _update_cfe_state(self, result):
        # EXTEND l10n_uy_edi
        """A transport failure is not an answer about the CFE: it must not overwrite a state given by DGI, and it
        leaves the document flagged so that it is queried again instead of being sent a second time."""
        if not result.get("connection_error"):
            self.connection_error = False
            return super()._update_cfe_state(result)

        for doc in self:
            doc._log_connection_error("\n - ".join(result.get("errors") or []))
        # Only the ones DGI never answered take the error; the rest keep the state it gave them
        pending = self.filtered(lambda doc: not doc._dgi_answered())
        pending.connection_error = True
        return super(L10nUyEdiDocument, pending)._update_cfe_state(result)

    def _dgi_answered(self):
        """DGI already gave a state for this CFE: it cannot be overwritten, nor the CFE sent again"""
        return not super()._can_edit()

    def _can_edit(self):
        # EXTEND l10n_uy_edi
        """While we ignore whether the CFE reached DGI, the document cannot be edited nor sent again"""
        return not self._dgi_answered() and not self.connection_error

    def _log_connection_error(self, message):
        """Leave a trace of the failed call without touching the diagnosis of the CFE itself"""
        self.ensure_one()
        _logger.info("UY EDI (CFE %s, state %s): %s", self.uuid, self.state or "new", message)
        if self._dgi_answered() and self.move_id:
            self.move_id.message_post(
                body=self.env._(
                    "The CFE status could not be refreshed, the state confirmed by DGI is kept: %s", message
                )
            )

    def action_update_dgi_state(self):
        # EXTEND l10n_uy_edi
        """Permitimos actualizar estado solo si tenemos UUID y si DGI todavia puede cambiarlo.
        Si hay error no hay nada que consultar, y si fue aceptado ya es definitivo.
        La excepcion es el error de conexion: ahi no sabemos si el CFE llego a DGI y consultar es la unica salida.
        Un rechazado se puede volver a consultar: DGI puede aceptarlo despues (ej. E06, monto mayor al habitual)"""
        for doc in self.filtered(lambda x: x.move_id.move_type not in ["in_invoice", "in_refund"]):
            if not doc.uuid:
                raise UserError(self.env._("Please return a 'UUID CFE Key' in order to continue"))
            if doc.state == "error" and not doc.connection_error:
                raise UserError(self.env._("You can not obtain the invoice with errors"))
            if doc.state not in ["received", "error", "rejected"]:
                raise UserError(self.env._("You can not update the state of an accepted invoice"))

        super().action_update_dgi_state()

    @api.model
    def _is_connection_info_incomplete(self, company):
        # EXTEND l10n_uy_edi
        """Intenta mandar mensaje de error de alerta si estas en ambiente de testing con datos
        de producción

        Return:
            False if everything is ok,
            Message if there is a problem or something missing"""
        res = self._ucfe_upstream_connection_check(company)
        inbox_url = self._get_ws_url("inbox", company)
        query_url = self._get_ws_url("query", company)

        # Just in case they put production info in a testing environment by mistake
        if company.l10n_uy_edi_ucfe_env == "testing" and ("prod" in inbox_url or "prod" in query_url):
            res = (res or "") + self.env._(
                "Testing environment with production data. Please check/adjust the configuration"
            )
        return res

    @api.model
    @flag(FAST_UCFE_FLAG, "_ucfe_upstream_connection_check_if_missing")
    def _ucfe_upstream_connection_check(self, company):
        return super()._is_connection_info_incomplete(company)

    @api.model
    def _ucfe_upstream_connection_check_if_missing(self, company):
        # upstream builds its message with company.fields_get([]), which computes every selection of
        # res.company (chart_template alone takes ~1 s) on each UCFE call: only call it if data is missing
        fields_complete = all(
            company[fname]
            for fname in (
                "l10n_uy_edi_ucfe_env",
                "l10n_uy_edi_ucfe_password",
                "l10n_uy_edi_ucfe_commerce_code",
                "l10n_uy_edi_ucfe_terminal_code",
            )
        )
        if (
            fields_complete
            and self._get_ws_url("inbox", company)
            and self._get_ws_url("query", company)
            and self._get_ucfe_username(company)
        ):
            return False
        return super()._is_connection_info_incomplete(company)

    def _get_report_params(self):
        # EXTEND l10n_uy_edi
        """
        En Odoo oficial se imprime el reporte PDF en inglés sólo cuando el partner no es uruguayo,
        y la adenda en hoja separada siempre que supere las 6 líneas, teniendo un máximo de 140
        caracteres por línea.
        Extendemos para que los usuarios puedan definir el formato de reporte a utilizar, en casos
        diferentes a los que contempla Odoo oficial.
        Parámetros personalizados:
        - nombreParametros: puede contener "reporte", "formato" y/o "adenda"
        - valoresParametros: valores correspondientes respetando el orden
        - "reporte": nombre del reporte alternativo, "codigo" para códigos de ítems, o "ingles"
        - "formato": valor "rollo"
        - "adenda": valor "true" para adenda en página separada

        IMPORTANTE: Los valores personalizados de "reporte" (distintos de "ingles") deben ser únicos.
        No pueden coexistir múltiples valores para el parámetro "reporte".

        Ejemplos válidos:
        - [["adenda"], ["true"]]
        - [["reporte"], ["ingles"]]
        - [["reporte"], ["secundario"]]
        - [["adenda", "reporte"], ["true", "ingles"]]

        Ejemplos NO válidos:
        - [["reporte", "reporte"], ["secundario", "ingles"]]
        """
        endpoint, params = super()._get_report_params()
        user_report_params = safe_eval.safe_eval(self.company_id.l10n_uy_report_params or "[]")

        available_doc_codes = (
            self.env.ref("l10n_uy.dc_e_ticket")
            | self.env.ref("l10n_uy.dc_cn_e_ticket")
            | self.env.ref("l10n_uy.dc_dn_e_ticket")
            | self.env.ref("l10n_uy.dc_e_inv_exp")
            | self.env.ref("l10n_uy.dc_cn_e_inv_exp")
            | self.env.ref("l10n_uy.dc_dn_e_inv_exp")
        ).mapped("code")

        user_params = {}
        if user_report_params:
            if "Parametros" not in endpoint:
                endpoint += "ConParametros"

            user_params["nombreParametros"] = {"string": []}
            user_params["valoresParametros"] = {"string": []}

            for param_name, param_value in zip(user_report_params[0], user_report_params[1]):
                if param_name in ["adenda", "formato", "reporte"]:
                    if (
                        param_name == "reporte"
                        and param_value == "ingles"
                        and self.l10n_latam_document_type_id.code not in available_doc_codes
                    ):
                        continue
                    user_params["nombreParametros"]["string"].append(param_name)
                    user_params["valoresParametros"]["string"].append(param_value)

        return endpoint, user_params or params

    def unlink(self):
        """Extendemos unlink para prevenir la eliminación de documentos EDI que tienen errores.

        El módulo oficial l10n_uy_edi elimina documentos EDI con errores después del action_post,
        pero nosotros queremos preservar esos errores para que sean visibles en la factura posteada.
        """
        # Prevenir eliminación de documentos que tienen errores (mensajes)
        # Solo permitir eliminación si NO hay mensaje de error O si es eliminación manual
        docs_with_errors = self.filtered(lambda doc: doc.message and doc.move_id.l10n_uy_edi_error)
        docs_to_delete = self - docs_with_errors

        # Solo eliminar documentos que NO tienen errores
        if docs_to_delete:
            return super(L10nUyEdiDocument, docs_to_delete).unlink()

        return True

    def cron_l10n_uy_edi_get_vendor_bills(self, batch_size=10):
        """Agregamos chequeo para evitar que el cron se corra en runbot, lo cual genera errores al no tener datos de producción

        También prevenimos la ejecución si alguna compañía UY tiene configuración incompleta para evitar warnings innecesarios"""
        if not tools.config.get("test_enable") and not self.env["ir.config_parameter"].sudo().get_param(
            "saas_client.database_uuid", False
        ):
            return

        return super().cron_l10n_uy_edi_get_vendor_bills(batch_size=batch_size)

    @flag(FAST_UCFE_FLAG, "_ucfe_ws_call_cached_wsdl")
    def _ucfe_ws_call(self, company, endpoint, method, *args, **kwargs):
        # EXTEND l10n_uy_edi
        """Al validar facturas desde _post (cualquier usuario), el company llega sin sudo.
        Los campos de credenciales tienen groups="base.group_system", por lo que se necesita
        elevar privilegios para acceder a ellos.

        Esto es necesario ya que este metodo aca lo llamamos directo desde el post() en
        Odoo Oficial lo llama desde el asistente Send and Print que ya corre con move.sudo(),
        por eso no tenian este problema antes."""
        return super()._ucfe_ws_call(company.sudo(), endpoint, method, *args, **kwargs)

    def _ucfe_ws_call_cached_wsdl(self, company, endpoint, method, *args, **kwargs):
        # OVERRIDE l10n_uy_edi
        """Same call as upstream, with two changes:

        * The company goes with sudo, as in _ucfe_ws_call.
        * The client takes the WSDL from the company zeep cache (res.company._get_zeep_client__) instead of
          downloading it on every call. A POS sale makes two calls (send the CFE and get its PDF), and each one
          downloaded the WSDL again.
        """
        company = company.sudo()
        response = None
        errors = []

        if error := self._is_connection_info_incomplete(company):
            return {"response": None, "errors": [error]}
        url = self._get_ws_url(endpoint, company)
        if url and not url.endswith("?wsdl"):
            url += "?wsdl"
        try:
            client = self._ucfe_get_client(company, url)
            if args:
                response = client.service[method](*args)
            else:
                response = client.service[method](**kwargs)
        except (Timeout, ConnectionError, HTTPError) as exp:
            errors.append(self.env._("There was a problem with the connection with Uruware: %s", repr(exp)))

        return self._process_response(response, errors)

    def _ucfe_get_client(self, company, url):
        """Zeep client for a UCFE endpoint, with the WSDL cached per company"""
        username_token = UsernameToken(self._get_ucfe_username(company), company.l10n_uy_edi_ucfe_password)
        try:
            return company._get_zeep_client__(url, wsse=username_token, settings=Settings(raw_response=True))
        except Exception:
            # zeep caches every document (WSDL and the XSDs it imports) before parsing it: drop them all so an
            # invalid one (e.g. a maintenance page) is not reused
            company._get_zeep_cache__().clear()
            raise

    # Metodos nuevos

    def ux_uy_get_last_invoice_number(self, document_type):
        """Cuando la persona no tiene configurado para emitir el docuemnto en uruware deberia de saltarle
        este error. Necesitamos ver si lo agregamos a los check_moves

        El dia de mañana si quieremos un Consultar Comprobante de DGI podemos usar esto
        660 - Query to get next CFE number

        NOTE: This method take into account regular CFE documents (code < 200),
        does not take into account contingency documents

        With the document_type return the next number to be use for that document type.
        """
        # TODO este metodo esta implementado y funciona pero no lo estamos usando. tenemos dos opciones
        # 1. lo agregamos como un wizard similar a consultar ultimo DGI
        # 2. lo agregamos como parte de los checks, pero para ello necesitamos adaptarlo ya que no
        #    existe aun el edi_doc.
        self.ensure_one()
        res = False
        if int(document_type.code) != 0 and int(document_type.code) < 200:
            result = self._ucfe_inbox("660", {"TipoCfe": document_type.code})
            if errors := result.get("errors"):
                raise UserError(
                    self.env._(
                        "We were not able to get the info of the next invoice number: %(error)s",
                        error=errors,
                    )
                )

            response = result.get("response")
            if response is not None:
                next_number = response.findtext(".//{*}NumeroCfe", "")
                if not next_number:
                    raise UserError(
                        self.env._(
                            "You are not enabled to issue this document %(document)s, Please check your configuration settings",
                            document=document_type.display_name,
                        )
                    )
                res = int(next_number)
        return res
