import { OrderReceipt } from "@point_of_sale/app/screens/receipt_screen/receipt/order_receipt";
import { generateQRCodeDataUrl } from "@point_of_sale/utils";
import { formatFloat } from "@web/core/utils/numbers";
import { patch } from "@web/core/utils/patch";

// A sale with a validated CFE prints the CFE itself, from the XML signed by Uruware: no PDF to download.
patch(OrderReceipt.prototype, {
    get l10nUyCfe() {
        return this.order.l10n_uy_edi_cfe_receipt;
    },

    get l10nUyCfeQrCode() {
        return generateQRCodeDataUrl(this.l10nUyCfe.qr_url);
    },

    l10nUyAmount(value) {
        return formatFloat(value, { digits: [16, 2] });
    },

    l10nUyQty(value) {
        return formatFloat(value, { digits: [16, 3] });
    },
});
