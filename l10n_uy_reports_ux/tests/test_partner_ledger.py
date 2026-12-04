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

        cls.with_ci = cls._create_partner("Perez Juan", {"additional_identifiers": {"UY_CI": "34020101"}})
        cls.without_vat = cls._create_partner("Silva Ana", {})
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
    def _create_partner(cls, name, identifiers):
        return cls.env["res.partner"].create(
            {
                "name": name,
                "country_id": cls.env.ref("base.uy").id,
                **identifiers,
            }
        )

    def _get_partner_line_names(self, report, previous_options=None):
        options = self._generate_options(report, self.date, self.date, default_options=previous_options)
        names = {}
        for line in report._get_lines(options):
            model, res_id = report._get_model_info_from_id(line.id)
            if model == "res.partner" and res_id:
                names[res_id] = line.name
        return options, names

    def _patch_line_name(self, suffix_function):
        """Simulate another module that appends ``suffix_function(partner)`` to the partner line label."""
        handler = type(self.env["account.partner.ledger.report.handler"])
        original = handler._get_custom_groupby_map

        def with_suffix(self_handler):
            groupby_map = original(self_handler)
            label_builder = groupby_map["partner_id"]["label_builder"]

            def new_label_builder(ids):
                labels = label_builder(ids)
                for partner in self_handler.env["res.partner"].browse([id for id in labels if id]):
                    labels[partner.id] += suffix_function(partner)
                return labels

            groupby_map["partner_id"] = {**groupby_map["partner_id"], "label_builder": new_label_builder}
            return groupby_map

        return patch.object(handler, "_get_custom_groupby_map", with_suffix)

    def test_identification_shown_by_default(self):
        options, names = self._get_partner_line_names(self.report)

        self.assertTrue(options["l10n_uy_partner_identification"])
        self.assertEqual(names[self.with_ci.id], "Perez Juan (CI: 34020101)")
        self.assertEqual(names[self.without_vat.id], "Silva Ana")

    def test_identification_hidden_when_option_is_off(self):
        options, names = self._get_partner_line_names(self.report, {"l10n_uy_partner_identification": False})

        self.assertFalse(options["l10n_uy_partner_identification"])
        self.assertEqual(names[self.with_ci.id], "Perez Juan")

    def test_tax_id_shown_with_the_country_label(self):
        self.with_ci.write({"additional_identifiers": False, "vat": "215521750017"})

        names = self._get_partner_line_names(self.report)[1]

        self.assertEqual(names[self.with_ci.id], "Perez Juan (RUT: 215521750017)")

    def test_identification_added_by_another_module_is_replaced(self):
        """If another module also appends the identification, it shows only once with the option on
        and not at all with it off."""
        with self._patch_line_name(lambda partner: " (CI: 34020101)" if partner == self.with_ci else ""):
            names_on = self._get_partner_line_names(self.report)[1]
            names_off = self._get_partner_line_names(self.report, {"l10n_uy_partner_identification": False})[1]

        self.assertEqual(names_on[self.with_ci.id], "Perez Juan (CI: 34020101)")
        self.assertEqual(names_off[self.with_ci.id], "Perez Juan")

    def test_other_changes_to_the_name_are_kept(self):
        with self._patch_line_name(lambda partner: " [VIP]"):
            names_on = self._get_partner_line_names(self.report)[1]
            names_off = self._get_partner_line_names(self.report, {"l10n_uy_partner_identification": False})[1]

        self.assertEqual(names_on[self.with_ci.id], "Perez Juan [VIP] (CI: 34020101)")
        self.assertEqual(names_off[self.with_ci.id], "Perez Juan [VIP]")
        self.assertEqual(names_on[self.without_vat.id], "Silva Ana [VIP]")
