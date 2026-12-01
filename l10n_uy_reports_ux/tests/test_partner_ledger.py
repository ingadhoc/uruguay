##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from unittest.mock import patch

from odoo import Command, fields
from odoo.addons.account_reports.tests.common import TestAccountReportsCommon
from odoo.tests.common import tagged


@tagged("post_install_l10n", "post_install", "-at_install")
class TestPartnerLedger(TestAccountReportsCommon):
    @classmethod
    @TestAccountReportsCommon.setup_country("uy")
    def setUpClass(cls):
        super().setUpClass()
        cls.report = cls.env.ref("account_reports.partner_ledger_report")
        cls.date = fields.Date.today()

        cls.with_ci = cls._create_partner("Perez Juan", "34020101")
        cls.without_vat = cls._create_partner("Silva Ana", False)
        cls.env["account.move"].create(
            {
                "move_type": "entry",
                "date": cls.date,
                "line_ids": [
                    Command.create(
                        {
                            "account_id": cls.company_data["default_account_receivable"].id,
                            "partner_id": partner.id,
                            "debit": 100.0,
                        }
                    )
                    for partner in cls.with_ci + cls.without_vat
                ]
                + [
                    Command.create(
                        {
                            "account_id": cls.company_data["default_account_revenue"].id,
                            "credit": 200.0,
                        }
                    )
                ],
            }
        ).action_post()

    @classmethod
    def _create_partner(cls, name, vat):
        return cls.env["res.partner"].create(
            {
                "name": name,
                "vat": vat,
                "l10n_latam_identification_type_id": cls.env.ref("l10n_uy.it_ci").id,
                "country_id": cls.env.ref("base.uy").id,
            }
        )

    def _get_partner_line_names(self, report, previous_options=None):
        options = self._generate_options(report, self.date, self.date, default_options=previous_options)
        lines = report._get_lines(options)
        return options, {
            report._get_res_id_from_line_id(line["id"], "res.partner"): line["name"]
            for line in lines
            if report._get_res_id_from_line_id(line["id"], "res.partner")
        }

    def _activate_spanish(self):
        # The Spanish names of the types are the long ones, as loaded by l10n_uy and l10n_latam_base
        self.env["res.lang"]._activate_lang("es_419")
        self.env.ref("l10n_uy.it_ci").update_field_translations("name", {"es_419": "Cédula de Identidad"})
        self.env.ref("l10n_latam_base.it_pass").update_field_translations("name", {"es_419": "Pasaporte"})
        return self.report.with_context(lang="es_419")

    def _patch_line_name(self, suffix_function):
        """Simulate another module that appends ``suffix_function(partner)`` to the partner line name."""
        handler = type(self.env["account.partner.ledger.report.handler"])
        original = handler._get_report_line_partners

        def with_suffix(self_handler, options, partner, partner_values, level_shift=0):
            res = original(self_handler, options, partner, partner_values, level_shift=level_shift)
            if partner:
                res["name"] += suffix_function(partner)
            return res

        return patch.object(handler, "_get_report_line_partners", with_suffix)

    def test_identification_shown_by_default_with_short_code(self):
        report = self._activate_spanish()

        options, names = self._get_partner_line_names(report)

        self.assertTrue(options["l10n_uy_partner_identification"])
        self.assertEqual(names[self.with_ci.id], "Perez Juan (CI: 34020101)")
        self.assertEqual(names[self.without_vat.id], "Silva Ana")

    def test_identification_hidden_when_option_is_off(self):
        options, names = self._get_partner_line_names(self.report, {"l10n_uy_partner_identification": False})

        self.assertFalse(options["l10n_uy_partner_identification"])
        self.assertEqual(names[self.with_ci.id], "Perez Juan")

    def test_non_uruguayan_type_shown_in_user_language(self):
        report = self._activate_spanish()
        self.with_ci.l10n_latam_identification_type_id = self.env.ref("l10n_latam_base.it_pass")

        names = self._get_partner_line_names(report)[1]

        self.assertEqual(names[self.with_ci.id], "Perez Juan (Pasaporte: 34020101)")

    def test_identification_of_l10n_ar_account_reports_is_replaced(self):
        """l10n_ar_account_reports appends the type name in the user language: it shows only once with
        the option on and not at all with it off."""
        report = self._activate_spanish()

        def ar_suffix(partner):
            if partner.l10n_latam_identification_type_id.name and partner.vat:
                return " (%s: %s)" % (partner.l10n_latam_identification_type_id.name, partner.vat)
            return ""

        with self._patch_line_name(ar_suffix):
            names_on = self._get_partner_line_names(report)[1]
            names_off = self._get_partner_line_names(report, {"l10n_uy_partner_identification": False})[1]

        self.assertEqual(names_on[self.with_ci.id], "Perez Juan (CI: 34020101)")
        self.assertEqual(names_off[self.with_ci.id], "Perez Juan")

    def test_other_changes_to_the_name_are_kept(self):
        with self._patch_line_name(lambda partner: " [VIP]"):
            names_on = self._get_partner_line_names(self.report)[1]
            names_off = self._get_partner_line_names(self.report, {"l10n_uy_partner_identification": False})[1]

        self.assertEqual(names_on[self.with_ci.id], "Perez Juan [VIP] (CI: 34020101)")
        self.assertEqual(names_off[self.with_ci.id], "Perez Juan [VIP]")
        self.assertEqual(names_on[self.without_vat.id], "Silva Ana [VIP]")
