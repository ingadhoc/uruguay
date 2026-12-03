# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import models


class AccountPartnerLedgerReportHandler(models.AbstractModel):
    _inherit = "account.partner.ledger.report.handler"

    def _custom_options_initializer(self, report, options, previous_options):
        super()._custom_options_initializer(report, options, previous_options)
        options["l10n_uy_partner_identification"] = previous_options.get("l10n_uy_partner_identification", True)

    def _build_partner_lines(self, report, options, level_shift=0):
        # Done here and not in _get_report_line_partners so it runs after every override of it:
        # l10n_ar_account_reports also appends the identification, which must show only once with
        # the option on and not at all with it off.
        lines, totals_by_column_group = super()._build_partner_lines(report, options, level_shift=level_shift)
        show_identification = options.get("l10n_uy_partner_identification")
        partner_id_by_line = {line["id"]: report._get_res_id_from_line_id(line["id"], "res.partner") for line in lines}
        partners = self.env["res.partner"].browse(
            [partner_id for partner_id in partner_id_by_line.values() if partner_id]
        )
        partner_by_id = {partner.id: partner for partner in partners}
        for line in lines:
            partner = partner_by_id.get(partner_id_by_line[line["id"]])
            if not partner or not partner.vat or not partner.l10n_latam_identification_type_id:
                continue
            identification_type = partner.l10n_latam_identification_type_id
            # Remove only the exact text l10n_ar_account_reports appends, keeping any other change to the name
            ar_suffix = " (%s: %s)" % (identification_type.name, partner.vat)
            name = line["name"].replace(ar_suffix, "")
            if show_identification:
                doc_info = "%s: %s" % (self._l10n_uy_get_identification_type_label(identification_type), partner.vat)
                name = "%s (%s)" % (name[: 128 - len(doc_info) - 3], doc_info)
            line["name"] = name
        return lines, totals_by_column_group

    def _l10n_uy_get_identification_type_label(self, identification_type):
        # Uruguayan types keep their short code (CI, RUT / RUC) in English, as shown in 17.0; their
        # Spanish name is the long one. Any other type is shown in the user language.
        if identification_type.country_id.code == "UY":
            return identification_type.with_context(lang="en_US").name
        return identification_type.name
