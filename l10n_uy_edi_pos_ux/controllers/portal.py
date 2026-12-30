from odoo import http
from odoo.addons.account.controllers.portal import PortalAccount
from odoo.exceptions import AccessError, MissingError
from odoo.http import content_disposition, request


class PortalAccountUy(PortalAccount):
    @http.route()
    def portal_my_invoice_detail(self, invoice_id, access_token=None, report_type=None, download=False, **kw):
        try:
            invoice_sudo = self._document_check_access("account.move", invoice_id, access_token)
        except (AccessError, MissingError):
            return request.redirect("/my")
        if invoice_sudo._l10n_uy_edi_pos_is_einvoice():
            # The only printable version is the PDF of Uruware: never the Odoo report nor a proforma
            legal_pdf = invoice_sudo._l10n_uy_edi_pos_portal_legal_pdf()
            if report_type in ("html", "pdf", "text"):
                if not legal_pdf:
                    # The page with the error, without asking Uruware a second time as a redirect would
                    return super().portal_my_invoice_detail(invoice_id, access_token=access_token, **kw)
                # Only the PDF, also to download: Odoo would zip it with the XML of the CFE
                content = legal_pdf.raw
                disposition = "attachment" if download else "inline"
                headers = [
                    ("Content-Type", "application/pdf"),
                    ("Content-Length", len(content)),
                    ("Content-Disposition", content_disposition(legal_pdf.name, disposition_type=disposition)),
                ]
                return request.make_response(content, headers)
        return super().portal_my_invoice_detail(
            invoice_id, access_token=access_token, report_type=report_type, download=download, **kw
        )
