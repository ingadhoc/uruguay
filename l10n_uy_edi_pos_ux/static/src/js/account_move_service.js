import { AccountMoveService } from "@account/services/account_move_service";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { CfeErrorDialog } from "./cfe_error_dialog";

// The invoice of a Uruguayan sale is printed with the PDF of Uruware, asked the first time it is printed.
// Without a validated CFE there is no legal PDF: the cashier gets the error instead of a proforma.
patch(AccountMoveService.prototype, {
    async downloadPdf(accountMoveId, target = "download") {
        // Only a POS that invoices with an electronic journal of Uruguay changes; the rest works as in Odoo
        if (!this.env.services.pos?.config?.l10n_uy_edi_is_electronic) {
            return super.downloadPdf(...arguments);
        }
        const result = await this.orm.call("account.move", "l10n_uy_edi_pos_download_invoice", [[accountMoveId]]);
        if (result.action) {
            // The PDF of Uruware is on the invoice now: printed as Odoo prints any invoice
            return super.downloadPdf(...arguments);
        }
        this.dialog.add(CfeErrorDialog, {
            title: _t("The invoice cannot be printed"),
            message: result.message,
            error: result.error || "",
        });
    },
});
