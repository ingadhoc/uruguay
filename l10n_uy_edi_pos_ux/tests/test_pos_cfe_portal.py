import base64
from unittest.mock import patch

from odoo.addons.account.tests.common import AccountTestInvoicingHttpCommon
from odoo.tests import tagged

from .common import TestPosCfeErrorCommon

GET_PDF = "odoo.addons.l10n_uy_edi.models.l10n_uy_edi_document.L10n_Uy_EdiDocument._get_pdf"
NOT_ISSUED = "The tax receipt was not issued"
PDF_NOT_AVAILABLE = "The PDF of the tax receipt is not available yet"


@tagged("-at_install", "post_install", "post_install_l10n")
class TestPosCfePortal(AccountTestInvoicingHttpCommon, TestPosCfeErrorCommon):
    """The QR of the POS ticket opens the invoice in the portal: the PDF of Uruware or the error, never a proforma."""

    def _scan_qr(self, order):
        response = self.url_open(f"/pos/ticket/validate?access_token={order.access_token}")
        self.assertEqual(response.status_code, 200)
        self.assertIn(f"/my/invoices/{order.account_move.id}", response.url)
        self.assertNotIn("report_type=html", response.text, "The Odoo report (proforma) is never rendered")
        return response

    def _print(self, invoice):
        return self.url_open(invoice.get_portal_url(report_type="pdf"))

    def _accepted_sale(self):
        order = self._sell(self._create_config())
        self.assertEqual(order.account_move.l10n_uy_edi_cfe_state, "accepted")
        # With real credentials, so the PDF is asked to Uruware and not rendered by Odoo as in demo mode
        self.company_uy.write({"l10n_uy_edi_ucfe_env": "testing", "l10n_uy_edi_ucfe_password": "password_xxx"})
        return order

    def test_qr_cfe_error(self):
        self._cfe_error_mode()
        order = self._sell(self._create_config())
        self.assertIn(NOT_ISSUED, self._scan_qr(order).text)
        response = self._print(order.account_move)
        self.assertNotEqual(response.headers.get("Content-Type"), "application/pdf")
        self.assertIn(NOT_ISSUED, response.text)
        self.assertFalse(order.account_move.invoice_pdf_report_id)

    def test_qr_uruware_pdf(self):
        """Scanning the QR asks Uruware for the PDF, previews it and leaves it attached to the invoice."""
        order = self._accepted_sale()
        invoice = order.account_move
        content = self._uruware_pdf()
        with patch(GET_PDF, autospec=True, return_value={"file_content": base64.b64encode(content)}) as get_pdf:
            page = self._scan_qr(order)
            self.assertEqual(get_pdf.call_count, 1, "Uruware is asked when the QR is scanned")
            pdf = invoice.invoice_pdf_report_id
            self.assertEqual(pdf.raw, content)
            self.assertEqual(invoice.message_main_attachment_id, pdf)
            self.assertIn(pdf, invoice._get_mail_thread_data_attachments(), "Listed with the invoice in the backend")

            self.assertNotIn(NOT_ISSUED, page.text)
            self.assertNotIn(PDF_NOT_AVAILABLE, page.text)
            self.assertEqual(
                page.text.count("/pdfjs/web/viewer.html"), 1, "Only one viewer, not also the l10n_uy_ux one"
            )
            self.assertIn('class="o_portal_html_view ', page.text, "Other views find the block by its static class")
            self.assertIn(invoice._l10n_uy_edi_pos_legal_pdf_viewer_url().replace("&", "&amp;"), page.text)
            self.assertIn(invoice.get_portal_url(report_type="pdf").replace("&", "&amp;"), page.text)
            self.assertEqual(self.url_open(invoice._l10n_uy_edi_pos_legal_pdf_viewer_url()).status_code, 200)
            response = self._print(invoice)
            self.assertEqual(response.headers.get("Content-Type"), "application/pdf")
            self.assertEqual(response.content, content)
            self._scan_qr(order)
        self.assertEqual(get_pdf.call_count, 1, "Then the PDF stays on the invoice and Uruware is not asked again")

    def test_qr_download_asks_uruware_again(self):
        """Without the PDF the page says so and shows Download, which asks Uruware again each time."""
        order = self._accepted_sale()
        invoice = order.account_move
        download_url = invoice.get_portal_url(report_type="pdf", download=True)
        with patch(GET_PDF, autospec=True, return_value={"errors": ["Uruware is down"]}) as get_pdf:
            page = self._scan_qr(order)
            self.assertIn(PDF_NOT_AVAILABLE, page.text)
            self.assertNotIn(NOT_ISSUED, page.text, "The CFE was issued: only its PDF is missing")
            self.assertIn(download_url.replace("&", "&amp;"), page.text)
            retry = self.url_open(download_url)
            self.assertIn(PDF_NOT_AVAILABLE, retry.text)
            self.assertNotEqual(retry.headers.get("Content-Type"), "application/pdf")
        self.assertEqual(get_pdf.call_count, 2, "Once when scanning and once per click on Download")

        content = self._uruware_pdf()
        with patch(GET_PDF, autospec=True, return_value={"file_content": base64.b64encode(content)}):
            response = self.url_open(download_url)
        self.assertEqual(response.headers.get("Content-Type"), "application/pdf")
        self.assertIn("attachment", response.headers.get("Content-Disposition", ""))
        self.assertEqual(response.content, content)
        self.assertTrue(invoice.invoice_pdf_report_id, "Downloaded and attached to the invoice")

    def test_qr_uruware_fails_logged_once(self):
        """The customer may scan the QR many times: only the first failure is logged on the invoice."""
        order = self._accepted_sale()
        invoice = order.account_move
        timeouts = []

        def get_pdf(document):
            timeouts.append(document.env.context.get("l10n_uy_edi_pos_ucfe_timeout"))
            return {"errors": ["Uruware is down"]}

        with patch(GET_PDF, autospec=True, side_effect=get_pdf):
            for _scan in range(3):
                self.assertIn(PDF_NOT_AVAILABLE, self._scan_qr(order).text)
            self.url_open(invoice.get_portal_url(report_type="pdf", download=True))
        self.assertEqual(len(timeouts), 4, "Uruware is asked again each time")
        self.assertTrue(all(timeouts), "With the short timeout of the portal")
        self.assertTrue(invoice.l10n_uy_edi_error, "The backend shows that the PDF is missing")
        logged = self.env["mail.message"].search(
            [("model", "=", "account.move"), ("res_id", "=", invoice.id), ("body", "ilike", "Uruware is down")]
        )
        self.assertEqual(len(logged), 1)

        content = self._uruware_pdf()
        with patch(GET_PDF, autospec=True, return_value={"file_content": base64.b64encode(content)}):
            self._scan_qr(order)
        self.assertEqual(invoice.invoice_pdf_report_id.raw, content, "Once Uruware answers, the PDF is attached")
        self.assertEqual(invoice.message_main_attachment_id, invoice.invoice_pdf_report_id)
        self.assertFalse(invoice.l10n_uy_edi_error)

    def test_qr_uruware_answer_is_not_a_pdf(self):
        order = self._accepted_sale()
        not_a_pdf = {"file_content": base64.b64encode(b"Internal error"), "errors": ["Response Error - Code: 1"]}
        with patch(GET_PDF, autospec=True, return_value=not_a_pdf):
            self.assertIn(PDF_NOT_AVAILABLE, self._scan_qr(order).text)
        self.assertFalse(order.account_move.invoice_pdf_report_id)
        self.assertFalse(self._pdf_attachments(order.account_move), "Nothing is kept, so the next scan asks again")

    def test_qr_uruware_fails(self):
        order = self._accepted_sale()
        with patch(GET_PDF, autospec=True, return_value={"errors": ["Uruware is down"]}):
            self.assertIn(PDF_NOT_AVAILABLE, self._scan_qr(order).text)
        with patch(GET_PDF, autospec=True, side_effect=Exception("Unexpected answer")):
            self.assertIn(PDF_NOT_AVAILABLE, self._scan_qr(order).text)
            self.assertIn(PDF_NOT_AVAILABLE, self._print(order.account_move).text)
        self.assertFalse(order.account_move.invoice_pdf_report_id)
