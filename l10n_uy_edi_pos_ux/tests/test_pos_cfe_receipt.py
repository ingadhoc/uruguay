import base64

from odoo.tests import tagged

from .common import TestPosCfeErrorCommon

SIGNED_CFE = """<?xml version="1.0" encoding="utf-8"?>
<CFE version="1.0" xmlns="http://cfe.dgi.gub.uy"><{tag}><TmstFirma>2026-12-14T15:53:12-03:00</TmstFirma>
<Encabezado><IdDoc><TipoCFE>{code}</TipoCFE><Serie>A</Serie><Nro>1234</Nro><FchEmis>2026-12-14</FchEmis>
<FmaPago>{payment}</FmaPago><FchVenc>2026-12-14</FchVenc></IdDoc>
<Emisor><RUCEmisor>215521750017</RUCEmisor><RznSoc>UY Company</RznSoc><DomFiscal>Main street 123</DomFiscal>
<Ciudad>Montevideo</Ciudad><Departamento>Montevideo</Departamento></Emisor>{receptor}
<Totales><TpoMoneda>UYU</TpoMoneda><MntNetoIvaTasaMin>100.00</MntNetoIvaTasaMin>
<MntNetoIVATasaBasica>1000.00</MntNetoIVATasaBasica><IVATasaMin>10</IVATasaMin><IVATasaBasica>22</IVATasaBasica>
<MntIVATasaMin>10.00</MntIVATasaMin><MntIVATasaBasica>220.00</MntIVATasaBasica><MntTotal>1330.00</MntTotal>
<CantLinDet>2</CantLinDet><MntPagar>1330.00</MntPagar></Totales></Encabezado>
<Detalle><Item><NroLinDet>1</NroLinDet><IndFact>3</IndFact><NomItem>UY POS product</NomItem><Cantidad>2.000</Cantidad>
<UniMed>Unit</UniMed><PrecioUnitario>610.000000</PrecioUnitario><MontoItem>1220.00</MontoItem></Item>
<Item><NroLinDet>2</NroLinDet><IndFact>2</IndFact><NomItem>Bread</NomItem><Cantidad>1.000</Cantidad>
<UniMed>Unit</UniMed><PrecioUnitario>110.000000</PrecioUnitario><MontoItem>110.00</MontoItem></Item></Detalle>
<CAEData><CAE_ID>90260001010</CAE_ID><DNro>1</DNro><HNro>9999999</HNro><FecVenc>2027-12-31</FecVenc></CAEData>
</{tag}>{signature}</CFE>"""
SIGNATURE = """<Signature xmlns="http://www.w3.org/2000/09/xmldsig#"><SignedInfo><Reference URI="">
<DigestValue>8gQA6W5kc8rB+XKpW/IsB0jUNIPJfSHGQqvBylchEPw=</DigestValue></Reference></SignedInfo></Signature>"""
RECEPTOR = """<Receptor><TipoDocRecep>2</TipoDocRecep><CodPaisRecep>UY</CodPaisRecep><DocRecep>218435730016</DocRecep>
<RznSocRecep>UY Customer</RznSocRecep><DirRecep>Other street 456</DirRecep><CiudadRecep>Maldonado</CiudadRecep>
</Receptor>"""


@tagged("-at_install", "post_install", "post_install_l10n")
class TestPosCfeReceipt(TestPosCfeErrorCommon):
    def _sell_with_cfe(self, xml, env="testing"):
        """A sale whose CFE was validated, with the XML that Uruware signed and returned. Sold in demo mode, so
        Uruware is not called; the environment is set after it."""
        order = self._sell(self._create_config())
        order.account_move.l10n_uy_edi_document_id.attachment_file = base64.b64encode(xml.encode())
        self.company_uy.l10n_uy_edi_ucfe_env = env
        order.invalidate_recordset(["l10n_uy_edi_cfe_receipt"])
        return order

    def _cfe(self, code="101", tag="eTck", receptor="", payment="1", signature=SIGNATURE):
        return SIGNED_CFE.format(code=code, tag=tag, receptor=receptor, payment=payment, signature=signature)

    def test_e_ticket_receipt(self):
        """The receipt has what the legal printed CFE shows, read from the signed XML."""
        receipt = self._sell_with_cfe(self._cfe()).l10n_uy_edi_cfe_receipt
        self.assertEqual((receipt["serie"], receipt["number"], receipt["doc_code"]), ("A", "1234", "101"))
        self.assertFalse(receipt["receptor"], "An e-Ticket without receiver is for a final consumer")
        self.assertFalse(receipt["credit"])
        self.assertEqual(receipt["security_code"], "8gQA6W")
        self.assertEqual(
            receipt["qr_url"],
            "https://www.efactura.dgi.gub.uy/consultaQRPrueba/cfe?215521750017,101,A,1234,1330.00,14/12/2026,"
            "8gQA6W5kc8rB%2bXKpW%2fIsB0jUNIPJfSHGQqvBylchEPw%3d",
        )
        self.assertEqual(receipt["verify_url"], "https://www.ucfe.com.uy/consultacfe/?rut=215521750017")
        self.assertEqual(
            [(subtotal["kind"], subtotal["rate"], subtotal["amount"]) for subtotal in receipt["subtotals"]],
            [("taxed", 10, 100), ("taxed", 22, 1000), ("vat", 10, 10), ("vat", 22, 220)],
        )
        self.assertEqual(receipt["total"], 1330)
        self.assertEqual([line["amount"] for line in receipt["lines"]], [1220, 110])
        self.assertEqual(
            receipt["cae"], {"number": "90260001010", "start": "A1", "end": "A9999999", "expiry": "31/12/2027"}
        )
        self.assertTrue(receipt["testing"])

    def test_e_invoice_receipt(self):
        """An e-Invoice shows the buyer, and production uses the QR of DGI without the test path."""
        cfe = self._cfe(code="111", tag="eFact", receptor=RECEPTOR, payment="2")
        receipt = self._sell_with_cfe(cfe, env="production").l10n_uy_edi_cfe_receipt
        self.assertEqual(
            receipt["receptor"],
            {
                "is_ruc": True,
                "country": "UY",
                "doc_type": "RUC",
                "doc": "218435730016",
                "name": "UY Customer",
                "address": "Other street 456",
                "city": "Maldonado",
            },
        )
        self.assertTrue(receipt["credit"])
        self.assertTrue(
            receipt["qr_url"].startswith("https://www.efactura.dgi.gub.uy/consultaQR/cfe?215521750017,111,")
        )
        self.assertEqual(receipt["verify_url"], "www.dgi.gub.uy")
        self.assertFalse(receipt["testing"])

    def test_no_receipt_without_signed_cfe(self):
        """Without a signed CFE the POS prints its own receipt, never a CFE that looks legal."""
        self.assertFalse(self._sell_with_cfe(self._cfe(signature="")).l10n_uy_edi_cfe_receipt)

        self._cfe_error_mode()
        order = self._sell(self._create_config())
        self.assertEqual(order.l10n_uy_edi_cfe_state, "error")
        self.assertFalse(order.l10n_uy_edi_cfe_receipt)

    def test_credit_note_to_identified_customer_with_discount(self):
        """A credit note of an e-Ticket to a customer with ID card: final consumer with the ID, the corrected CFE and
        the discount of the line."""
        cfe = (
            self._cfe(
                code="102",
                tag="eTck",
                receptor="<Receptor><TipoDocRecep>3</TipoDocRecep><CodPaisRecep>UY</CodPaisRecep><DocRecep>12345672</DocRecep>"
                "<RznSocRecep>UY Person</RznSocRecep></Receptor>",
            )
            .replace(
                "<MontoItem>1220.00</MontoItem>",
                "<DescuentoPct>5.000</DescuentoPct><DescuentoMonto>61.00</DescuentoMonto><MontoItem>1220.00</MontoItem>",
            )
            .replace(
                "<CAEData>",
                "<Referencia><Referencia><NroLinRef>1</NroLinRef><TpoDocRef>101</TpoDocRef><Serie>A</Serie>"
                "<NroCFERef>1000</NroCFERef><FechaCFEref>2026-12-13</FechaCFEref><MntCFEref>1330.00</MntCFEref>"
                "</Referencia></Referencia><CAEData>",
            )
        )
        receipt = self._sell_with_cfe(cfe).l10n_uy_edi_cfe_receipt
        self.assertFalse(receipt["is_invoice"])
        self.assertEqual(
            {key: receipt["receptor"][key] for key in ("country", "doc_type", "doc", "name")},
            {"country": "UY", "doc_type": "CI", "doc": "12345672", "name": "UY Person"},
        )
        self.assertEqual(
            [
                (ref["doc_type_name"], ref["serie"], ref["number"], ref["currency"], ref["amount"])
                for ref in receipt["references"]
            ],
            [(self.env.ref("l10n_uy.dc_e_ticket").name, "A", "1000", "$", 1330)],
        )
        self.assertEqual([line["discount"] for line in receipt["lines"]], [61, 0])
