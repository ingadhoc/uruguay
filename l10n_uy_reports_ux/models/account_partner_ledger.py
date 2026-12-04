# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models


class AccountPartnerLedgerReportHandler(models.AbstractModel):
    _inherit = "account.partner.ledger.report.handler"

    def _custom_options_initializer(self, report, options, previous_options):
        super()._custom_options_initializer(report, options, previous_options)
        options["l10n_uy_partner_identification"] = previous_options.get("l10n_uy_partner_identification", True)

    def _custom_line_postprocessor(self, report, options, lines):
        # Done after every label builder so the identification shows only once with the option on and
        # not at all with it off, even if another module also appends it.
        lines = super()._custom_line_postprocessor(report, options, lines)
        partner_id_by_line = {}
        for line in lines:
            model, res_id = report._get_model_info_from_id(line.id)
            if model == "res.partner" and res_id:
                partner_id_by_line[line.id] = res_id
        partners = self.env["res.partner"].browse(set(partner_id_by_line.values()))
        partner_by_id = {partner.id: partner for partner in partners}
        show_identification = options.get("l10n_uy_partner_identification")
        for line in lines:
            partner = partner_by_id.get(partner_id_by_line.get(line.id))
            doc_info = partner and self._l10n_uy_get_partner_identification(partner)
            if not doc_info:
                continue
            suffix = " (%s)" % doc_info
            name = (line.name or "").replace(suffix, "")
            if show_identification:
                name = name[: 128 - len(suffix)] + suffix
            line.name = name
        return lines

    def _l10n_uy_get_partner_identification(self, partner):
        identifier = partner._get_preferred_legal_entity_identifier_vals()
        if not identifier.get("value"):
            return ""
        # Tax ID identifiers (UY_RUT among them) have no label of their own
        label = identifier.get("label") or partner.commercial_partner_id.country_id.vat_label or partner.vat_label
        return "%s: %s" % (label, identifier["value"])
