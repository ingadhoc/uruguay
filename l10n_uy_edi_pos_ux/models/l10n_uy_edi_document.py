import base64
import binascii

from odoo import models


class L10nUyEdiDocument(models.Model):
    _inherit = "l10n_uy_edi.document"

    def _get_pdf(self):
        """For a POS e-invoice, Uruware may answer an error with content that is not a PDF: it is an error, never an
        attachment."""
        res = super()._get_pdf()
        if not (self.move_id and self.move_id._l10n_uy_edi_pos_is_einvoice()):
            return res
        if file_content := res.get("file_content"):
            try:
                is_pdf = b"%PDF-" in base64.b64decode(file_content)[:1024]
            except (binascii.Error, ValueError):
                is_pdf = False
            if not is_pdf:
                del res["file_content"]
                errors = res.get("errors") or []
                res["errors"] = [
                    *([errors] if isinstance(errors, str) else errors),
                    self.env._("Uruware did not return a PDF"),
                ]
        self._l10n_uy_edi_pos_log_pdf_result(res)
        return res

    def _l10n_uy_edi_pos_log_pdf_result(self, res):
        """l10n_uy_edi drops the errors of Uruware when it asks for the PDF. Logged here, only the first time: the
        customer may scan the QR many times. A validated CFE has no message, so it marks that one was logged."""
        if res.get("file_content"):
            self.message = False
        elif not self.message:
            errors = res.get("errors") or [self.env._("Uruware did not return a PDF")]
            self.message = "\n".join([errors] if isinstance(errors, str) else errors)
            self.move_id.message_post(
                body=self.env._("Error getting the PDF file: %s", self.message), subtype_xmlid="mail.mt_note"
            )
