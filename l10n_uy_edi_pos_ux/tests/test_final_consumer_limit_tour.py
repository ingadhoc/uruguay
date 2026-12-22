from odoo.addons.account.tests.common import AccountTestInvoicingHttpCommon
from odoo.tests import tagged

from .common import TestPosCfeErrorCommon


@tagged("-at_install", "post_install", "post_install_l10n")
class TestFinalConsumerLimitTour(AccountTestInvoicingHttpCommon, TestPosCfeErrorCommon):
    def test_final_consumer_limit_stops_the_sale(self):
        config = self._create_config()
        limit = config.l10n_uy_final_consumer_limit
        self.assertGreater(limit, 0)
        # The limit depends on the UYI and UYU rates of the database, so the price is taken from it
        self.env["product.product"].create(
            {
                "name": "Expensive product",
                "list_price": round(limit * 2),
                # Owned by the company, so its price is in pesos and the POS does not convert it
                "company_id": self.company_uy.id,
                "available_in_pos": True,
                "taxes_id": [(6, 0, self.tax_22.ids)],
            }
        )
        # No ID number nor address: the data DGI asks for above the limit is missing
        self.env["res.partner"].create({"name": "Unidentified customer"})
        config.open_ui()
        self.start_tour(f"/pos/ui/{config.id}", "l10n_uy_edi_pos_ux_final_consumer_limit", login=self.env.user.login)
        self.assertFalse(config.current_session_id.order_ids.filtered(lambda o: o.state != "draft"))
