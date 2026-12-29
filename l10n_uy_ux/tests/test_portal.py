import io
from urllib.parse import parse_qs, urlsplit

from lxml import html
from odoo.addons.account.tests.common import AccountTestInvoicingHttpCommon
from odoo.addons.l10n_uy_edi.tests.common import TestUyEdi
from odoo.tests import tagged
from odoo.tools.pdf import PdfFileWriter


@tagged("-at_install", "post_install", "post_install_l10n")
class TestPortal(AccountTestInvoicingHttpCommon, TestUyEdi):
    """The portal previews the PDF of Uruware, not the report of Odoo, which is not a legal document."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_uy.l10n_uy_edi_ucfe_env = "testing"
        cls.invoice = cls._create_move().with_context(l10n_uy_skip_edi_send=True)
        cls.invoice.action_post()
        cls.invoice.l10n_uy_edi_document_id = cls.env["l10n_uy_edi.document"].create(
            {"move_id": cls.invoice.id, "uuid": "am1777-17_uy_edi_test", "state": "accepted"}
        )

    def _attach_legal_pdf(self):
        writer = PdfFileWriter()
        writer.add_blank_page(width=100, height=100)
        stream = io.BytesIO()
        writer.write(stream)
        self.env["ir.attachment"].create(
            {
                "name": "CFE_A0000001.pdf",
                "res_model": "account.move",
                "res_id": self.invoice.id,
                "res_field": "invoice_pdf_report_file",
                "raw": stream.getvalue(),
            }
        )
        self.invoice.invalidate_recordset(["invoice_pdf_report_id", "invoice_pdf_report_file"])
        return stream.getvalue()

    def _portal_page(self):
        response = self.url_open(self.invoice.get_portal_url())
        self.assertEqual(response.status_code, 200)
        return response.text

    def test_preview_legal_pdf(self):
        content = self._attach_legal_pdf()
        page = html.fromstring(self._portal_page())
        viewer = page.xpath("//div[contains(@class, 'o_l10n_uy_legal_pdf')]/iframe/@src")
        self.assertTrue(viewer)
        file_url = parse_qs(urlsplit(viewer[0]).query)["file"][0]
        self.assertEqual(file_url, self.base_url() + self.invoice.get_portal_url(report_type="pdf"))
        self.assertTrue(
            page.xpath("//div[@style='display: none']/iframe[@id='invoice_html']"), "Standard preview hidden"
        )

        # The viewer opens this report. Called here because the controller renders html instead of pdf in tests
        report = self.env["account.move.send"]._get_default_pdf_report_id(self.invoice)
        pdf_content = (
            self.env["ir.actions.report"]
            .with_context(force_report_rendering=True)
            ._render_qweb_pdf(report.report_name, self.invoice.ids)[0]
        )
        self.assertEqual(pdf_content, content)

    def test_preview_without_legal_pdf(self):
        page = html.fromstring(self._portal_page())
        self.assertFalse(page.xpath("//div[contains(@class, 'o_l10n_uy_legal_pdf')]"))
        self.assertTrue(page.xpath("//iframe[@id='invoice_html']"))
        self.assertFalse(
            page.xpath("//div[@style='display: none']/iframe[@id='invoice_html']"), "Standard preview visible"
        )

    def test_preview_cfe_not_accepted(self):
        self._attach_legal_pdf()
        self.invoice.l10n_uy_edi_document_id.state = "error"
        self.assertNotIn("o_l10n_uy_legal_pdf", self._portal_page())
