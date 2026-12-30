import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as PaymentScreen from "@point_of_sale/../tests/pos/tours/utils/payment_screen_util";
import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("l10n_uy_edi_pos_ux_final_consumer_limit", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.addOrderline("Expensive product", "1"),
            // In Uruguay the POS always invoices, so the sale needs a customer: the limit applies to an unidentified one
            ProductScreen.clickPartnerButton(),
            ProductScreen.clickCustomer("Unidentified customer"),
            ProductScreen.clickPayButton(),
            PaymentScreen.clickPaymentMethod("Cash"),
            PaymentScreen.clickValidate(),
            Dialog.is({ title: "Identified customer required" }),
            Dialog.confirm(),
            // The sale was not validated: the cashier is still on the payment screen
            PaymentScreen.isShown(),
        ].flat(),
});
