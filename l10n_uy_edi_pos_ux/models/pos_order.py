import logging
import re
from urllib.parse import quote

from lxml import etree
from odoo import api, fields, models

_logger = logging.getLogger(__name__)

DGI_QR_URL = {
    "production": "https://www.efactura.dgi.gub.uy/consultaQR/cfe?",
    "testing": "https://www.efactura.dgi.gub.uy/consultaQRPrueba/cfe?",
}
# Where the printed CFE says it can be verified, as Uruware prints it: e-Ticket and e-Invoice families
VERIFY_URL = {"ticket": "https://www.ucfe.com.uy/consultacfe/?rut=%s", "invoice": "www.dgi.gub.uy"}
INVOICE_TYPES = {"111", "112", "113"}
# Receiver document types of DGI that are printed by their code
RECEPTOR_DOC_CODES = {"2": "RUC", "3": "CI", "6": "DNI", "7": "NIFE"}


def _local(node, tag):
    """First descendant with that tag, whatever its namespace and case, as the CFE tags vary in case."""
    found = node.xpath(
        ".//*[translate(local-name(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')=$tag]",
        tag=tag.lower(),
    )
    return found[0] if found else None


def _text(node, tag):
    found = _local(node, tag)
    return found.text.strip() if found is not None and found.text else ""


def _float(node, tag):
    value = _text(node, tag)
    return float(value) if value else 0.0


def _quote(value):
    """URL-encoded with lowercase escapes, as Uruware prints the QR (``=`` is ``%3d``)."""
    return re.sub(r"%[0-9A-F]{2}", lambda match: match.group().lower(), quote(value, safe=""))


def _date(value):
    """yyyy-mm-dd of the CFE to dd/mm/yyyy, as DGI shows it."""
    return "/".join(reversed(value.split("-"))) if value else ""


class PosOrder(models.Model):
    _inherit = "pos.order"

    l10n_uy_edi_cfe_state = fields.Selection(related="account_move.l10n_uy_edi_cfe_state")
    l10n_uy_edi_error = fields.Text(related="account_move.l10n_uy_edi_error")
    l10n_uy_edi_cfe_receipt = fields.Json(
        string="CFE receipt data",
        compute="_compute_l10n_uy_edi_cfe_receipt",
        help="Data of the signed CFE, so the POS prints it as its receipt without asking Uruware for the PDF.",
    )

    @api.depends("account_move.l10n_uy_edi_document_id.state", "account_move.l10n_uy_edi_document_id.attachment_id")
    def _compute_l10n_uy_edi_cfe_receipt(self):
        for order in self:
            order.l10n_uy_edi_cfe_receipt = order._l10n_uy_edi_get_cfe_receipt()

    def _generate_pos_order_invoice(self):
        return super(PosOrder, self.with_context(l10n_uy_edi_pos_sale=True))._generate_pos_order_invoice()

    def _l10n_uy_edi_get_cfe_receipt(self):
        """What the legal printed CFE shows, read from the XML signed by Uruware. False without a validated CFE."""
        self.ensure_one()
        edi_doc = self.account_move.l10n_uy_edi_document_id
        if (
            not self.config_id.l10n_uy_edi_is_electronic
            or edi_doc.state not in ("received", "accepted")
            or not edi_doc.attachment_id
        ):
            return False
        try:
            tree = etree.fromstring(edi_doc.attachment_id.raw)
        except etree.XMLSyntaxError:
            _logger.warning("The CFE XML of %s cannot be read", self.account_move.name)
            return False
        digest = _text(tree, "DigestValue")
        if not digest or _local(tree, "CAEData") is None:
            # Not signed: demo mode or a CFE that Uruware did not return
            return False
        return self._l10n_uy_edi_cfe_receipt_values(tree, digest)

    def _l10n_uy_edi_cfe_receipt_values(self, tree, digest):
        move = self.account_move
        company = self.company_id
        doc_code = _text(tree, "TipoCFE")
        serie = _text(tree, "Serie")
        number = _text(tree, "Nro")
        issue_date = _date(_text(tree, "FchEmis"))
        ruc = _text(tree, "RUCEmisor")
        total = _text(tree, "MntTotal")
        env = "production" if company.l10n_uy_edi_ucfe_env == "production" else "testing"
        qr_url = DGI_QR_URL[env] + ",".join([ruc, doc_code, serie, number, total, issue_date, _quote(digest)])

        totals = _local(tree, "Totales")
        receptor = _local(tree, "Receptor")
        cae = _local(tree, "CAEData")
        lines = []
        for item in tree.xpath(".//*[local-name()='Item']"):
            lines.append(
                {
                    "name": _text(item, "NomItem"),
                    "qty": _float(item, "Cantidad"),
                    "uom": _text(item, "UniMed"),
                    "price_unit": _float(item, "PrecioUnitario"),
                    "discount": _float(item, "DescuentoMonto"),
                    "amount": _float(item, "MontoItem"),
                }
            )
        min_rate, basic_rate = _float(totals, "IVATasaMin"), _float(totals, "IVATasaBasica")
        subtotals = [
            {"kind": kind, "rate": rate, "amount": _float(totals, tag)}
            for kind, rate, tag in (
                ("untaxed", 0, "MntNoGrv"),
                ("export", 0, "MntExpoyAsim"),
                ("taxed", min_rate, "MntNetoIvaTasaMin"),
                ("taxed", basic_rate, "MntNetoIVATasaBasica"),
                ("taxed_other", 0, "MntNetoIVAOtra"),
                ("vat", min_rate, "MntIVATasaMin"),
                ("vat", basic_rate, "MntIVATasaBasica"),
                ("vat_other", 0, "MntIVAOtra"),
            )
        ]
        return {
            "doc_type_name": move.l10n_latam_document_type_id.name,
            "is_invoice": doc_code in INVOICE_TYPES,
            "doc_code": doc_code,
            "serie": serie,
            "number": number,
            "credit": _text(tree, "FmaPago") == "2",
            "issuer": {
                "name": _text(tree, "RznSoc"),
                "address": _text(tree, "DomFiscal"),
                "city": _text(tree, "Ciudad"),
                "state": _text(tree, "Departamento"),
                "ruc": ruc,
            },
            "receptor": receptor is not None and self._l10n_uy_edi_cfe_receipt_receptor(receptor),
            "references": [
                self._l10n_uy_edi_cfe_receipt_reference(reference)
                for reference in tree.xpath(".//*[local-name()='Referencia'][*[local-name()='NroLinRef']]")
            ],
            "date": issue_date,
            "due_date": _date(_text(tree, "FchVenc")),
            "currency": _text(tree, "TpoMoneda"),
            "lines": lines,
            "subtotals": [subtotal for subtotal in subtotals if subtotal["amount"]],
            "total": _float(totals, "MntTotal"),
            "addenda": move._l10n_uy_edi_get_addenda() or "",
            "security_code": digest[:6],
            "qr_url": qr_url,
            "verify_url": VERIFY_URL["invoice"] if doc_code in INVOICE_TYPES else VERIFY_URL["ticket"] % ruc,
            "cae": {
                "number": _text(cae, "CAE_ID"),
                "start": serie + _text(cae, "DNro"),
                "end": serie + _text(cae, "HNro"),
                "expiry": _date(_text(cae, "FecVenc")),
            },
            "testing": env != "production",
        }

    def _l10n_uy_edi_cfe_receipt_receptor(self, receptor):
        doc_code = _text(receptor, "TipoDocRecep")
        country = _text(receptor, "CodPaisRecep")
        doc_type = RECEPTOR_DOC_CODES.get(doc_code) or {
            "4": self.env._("Other"),
            "5": self.env._("Passport"),
        }.get(doc_code, "")
        return {
            "is_ruc": doc_code == "2",
            "country": self.env._("Other") if country == "99" else country,
            "doc_type": doc_type,
            "doc": _text(receptor, "DocRecep") or _text(receptor, "DocRecepExt"),
            "name": _text(receptor, "RznSocRecep"),
            "address": _text(receptor, "DirRecep"),
            "city": _text(receptor, "CiudadRecep"),
        }

    def _l10n_uy_edi_cfe_receipt_reference(self, reference):
        """The CFE that a credit or debit note corrects, or the reason when it corrects many."""
        doc_code = _text(reference, "TpoDocRef")
        doc_type = doc_code and self.env["l10n_latam.document.type"].search(
            [("code", "=", doc_code), ("country_id.code", "=", "UY")], limit=1
        )
        currency = _text(reference, "TpoMonedaRef")
        return {
            "doc_type_name": doc_type.name if doc_type else "",
            "serie": _text(reference, "Serie"),
            "number": _text(reference, "NroCFERef"),
            "currency": "$" if currency in ("", "UYU") else currency,
            "amount": _float(reference, "MntCFEref"),
            "reason": _text(reference, "RazonRef"),
        }
