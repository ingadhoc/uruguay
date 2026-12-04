# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models


class AccountPartnerLedgerReportHandler(models.AbstractModel):
    _inherit = "account.partner.ledger.report.handler"

    def _custom_options_initializer(self, report, options, previous_options):
        super()._custom_options_initializer(report, options, previous_options)
        options["l10n_uy_partner_identification"] = previous_options.get("l10n_uy_partner_identification", True)

    def _build_partner_lines(self, report, options, level_shift=0):
        # Done here and not in _get_report_line_partners so it runs after every override of it: if
        # another module also appends the identification, it must show only once with the option on
        # and not at all with it off.
        lines, totals_by_column_group = super()._build_partner_lines(report, options, level_shift=level_shift)
        show_identification = options.get("l10n_uy_partner_identification")
        partner_id_by_line = {line["id"]: report._get_res_id_from_line_id(line["id"], "res.partner") for line in lines}
        partners = self.env["res.partner"].browse(
            [partner_id for partner_id in partner_id_by_line.values() if partner_id]
        )
        partner_by_id = {partner.id: partner for partner in partners}
        for line in lines:
            partner = partner_by_id.get(partner_id_by_line[line["id"]])
            doc_info = partner and self._l10n_uy_get_partner_identification(partner)
            if not doc_info:
                continue
            suffix = " (%s)" % doc_info
            name = line["name"].replace(suffix, "")
            if show_identification:
                name = name[: 128 - len(suffix)] + suffix
            line["name"] = name
        return lines, totals_by_column_group

    def _l10n_uy_get_partner_identification(self, partner):
        identifier = partner._get_preferred_legal_entity_identifier_vals()
        if not identifier.get("value"):
            return ""
        # Tax ID identifiers (UY_RUT among them) have no label of their own
        label = identifier.get("label") or partner.commercial_partner_id.country_id.vat_label or partner.vat_label
        return "%s: %s" % (label, identifier["value"])
