from odoo import models


class ResCompany(models.Model):
    _inherit = "res.company"

    def _get_zeep_client__(self, url, *args, **kwargs):  # noqa: PLW3201
        if timeout := self.env.context.get("l10n_uy_edi_pos_ucfe_timeout"):
            kwargs.setdefault("operation_timeout", timeout)
        return super()._get_zeep_client__(url, *args, **kwargs)
