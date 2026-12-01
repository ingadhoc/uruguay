# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models


class AccountPartnerLedgerReportHandler(models.AbstractModel):
    _inherit = "account.partner.ledger.report.handler"

    def _custom_options_initializer(self, report, options, previous_options):
        super()._custom_options_initializer(report, options, previous_options)
        options["l10n_uy_partner_identification"] = previous_options.get("l10n_uy_partner_identification", True)

    def _build_partner_lines(self, report, options, level_shift=0):
        # The name is rebuilt here and not in _get_report_line_partners so it wins over every override
        # of that method: l10n_ar_account_reports also appends the identification, which must show only
        # once with the option on and not at all with it off.
        lines, totals_by_column_group = super()._build_partner_lines(report, options, level_shift=level_shift)
        show_identification = options.get("l10n_uy_partner_identification")
        partner_id_by_line = {line["id"]: report._get_res_id_from_line_id(line["id"], "res.partner") for line in lines}
        # The English name of the identification type is its short code (CI, RUT / RUC), as shown in 17.0
        partners = (
            self.env["res.partner"]
            .with_context(lang="en_US")
            .browse([partner_id for partner_id in partner_id_by_line.values() if partner_id])
        )
        partner_by_id = {partner.id: partner for partner in partners}
        for line in lines:
            partner = partner_by_id.get(partner_id_by_line[line["id"]])
            if not partner:
                continue
            name = partner.name or ""
            if show_identification and partner.vat and partner.l10n_latam_identification_type_id:
                doc_info = "%s: %s" % (partner.l10n_latam_identification_type_id.name, partner.vat)
                line["name"] = "%s (%s)" % (name[: 128 - len(doc_info) - 3], doc_info)
            else:
                line["name"] = name[:128]
        return lines, totals_by_column_group
