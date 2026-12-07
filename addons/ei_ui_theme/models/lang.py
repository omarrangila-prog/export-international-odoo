from odoo import api, models


class ResLang(models.Model):
    _inherit = 'res.lang'

    @api.model
    def ei_day_first_dates(self):
        """DD/MM/YYYY on every active language (client, 7 Dec 2026). Returns the languages changed."""
        langs = self.with_context(active_test=True).search([('date_format', '!=', '%d/%m/%Y')])
        langs.write({'date_format': '%d/%m/%Y'})
        return langs.mapped('code')
