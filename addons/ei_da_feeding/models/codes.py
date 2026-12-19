"""Purchase codes tell the mill and the buying entity (client, 29 Nov 2026).

In the client's code list a purchase code names both: "<MILL> <BUYER> PUR & SLS" is bought from that mill by that group company.
The feeding screen therefore no longer asks Supplier and Purchased By first: they are read from the purchase code.

Which words of a code name mean which partner is the client's own data. It ships in the private package only
(client_data/purchase_code_words.json, applied to the setting 'ei_da_feeding.purchase_code_words' by the release); this public
source has no client names. Format: {"mills": [[regex, [partner name prefix, ...]], ...], "buyers": [...]}; the prefix "@company"
means the company itself.

How a code is linked, and how sure we are, is kept on the code:
  * 'code_name'  - read from the words of the code's own name and matched to exactly one existing partner. Shown on the screen,
                   with a Change button; never applied when a word matches no partner or several partners.
  * 'user'       - chosen by a person on the feeding screen (recorded in the chatter of the code).
  * 'accountant' - confirmed by the accountant.
Nothing is created: a mill or buying entity that is not a partner yet stays unresolved and the screen asks for it once.
"""
import re

from odoo import api, fields, models, _
from odoo.exceptions import UserError

import json

WORDS_PARAM = 'ei_da_feeding.purchase_code_words'


TRANSPORT_PARAM = 'ei_da_feeding.transport_code'   # the old code of Recovery of Transport (8.09 at the client), set by the private package

class EiLegacyCode(models.Model):
    _inherit = 'ei.legacy.code'

    mill_partner_id = fields.Many2one('res.partner', string='Bought from (mill)', tracking=True,
                                      help="For a purchase code: the mill the material is bought from.")
    buyer_partner_id = fields.Many2one('res.partner', string='Bought by', tracking=True,
                                       help="For a purchase code: the group company that buys (Purchase IN).")
    parties_source = fields.Selection([('code_name', 'Read from the code name'), ('user', 'Chosen on the feeding screen'),
                                       ('accountant', 'Confirmed by the accountant')], string='How the mill was linked', tracking=True)
    # stock (client, 16 Dec 2026, reports 8-9; owner chose the old system's way on 17 Dec 2026): a coil fed with a stock code as its
    # Sales code goes INTO that stock; a coil fed later with the stock code as its Purchase code is sold FROM it (see ei.da.line)
    is_stock = fields.Boolean('Stock code', tracking=True,
                              help="A purchase code that holds the company's own stock (e.g. a code named STOCK in the code list). On the "
                                   "feeding screen it can be chosen as the Sales code (the coil goes into this stock) and as the Purchase "
                                   "code (the coil is sold from this stock).")

    @api.model
    def _mark_stock_codes(self):
        """The client's stock codes (client_data/stock_codes.json of the private package: {"stock_codes": ["<code>", ...]}) are
        ticked as stock codes once; this public source names none. Codes ticked by hand stay ticked. Returns the codes ticked."""
        import os
        from odoo.modules.module import get_module_path
        base = get_module_path('export_international')
        path = base and os.path.join(base, 'client_data', 'stock_codes.json')
        if not path or not os.path.isfile(path):
            return self.browse()
        wanted = [str(c).strip() for c in (json.load(open(path)).get('stock_codes') or []) if str(c).strip()]
        codes = self.sudo().with_context(active_test=False).search([('legacy_code', 'in', wanted), ('source_sheet_key', '=', 'FOR PURCHASE'),
                                                                    ('is_stock', '=', False)])
        codes.with_context(ei_system=True).write({'is_stock': True})
        return codes

    @api.model
    def _transport_settings(self):
        """The client's transport code (client_data/transport_settings.json of the private package: {"transport_code": "<code>"}) is
        set once as ei_da_feeding.transport_code; a code already set stays. This public source names none."""
        import os
        from odoo.modules.module import get_module_path
        base = get_module_path('export_international')
        path = base and os.path.join(base, 'client_data', 'transport_settings.json')
        P = self.env['ir.config_parameter'].sudo()
        if path and os.path.isfile(path) and not P.get_str(TRANSPORT_PARAM):
            code = str(json.load(open(path)).get('transport_code') or '').strip()
            if code:
                P.set_str(TRANSPORT_PARAM, code)

    @api.model
    def _transport_code(self, company=None):
        """The code a coil's transport (Recovery of Transport, per MTL) is credited to, or an empty record when none is set."""
        code = (self.env['ir.config_parameter'].sudo().get_str(TRANSPORT_PARAM) or '').strip()
        if not code:
            return self.browse()
        return self.sudo().search([('legacy_code', '=', code), ('company_id', '=', (company or self.env.company).id)], limit=1)

    @api.constrains('is_stock', 'source_sheet_key')
    def _check_stock_sheet(self):
        for c in self:
            if c.is_stock and c.source_sheet_key != 'FOR PURCHASE':
                raise UserError(_("Only a purchase code (FOR PURCHASE) can be a stock code; %s is not.", c.legacy_code))

    @api.model
    def _words(self):
        try:
            data = json.loads(self.env['ir.config_parameter'].sudo().get_str(WORDS_PARAM) or '{}')
        except ValueError:
            data = {}
        return data.get('mills') or [], data.get('buyers') or []

    @api.model
    def _partner_by_words(self, name, table, flag):
        """The one partner whose name starts with the words the code name uses; None when unknown or ambiguous."""
        P = self.env['res.partner'].sudo()
        up = (name or '').upper()
        for pattern, starts in table:
            if not re.search(pattern, up):
                continue
            found = P.browse()
            for st in starts:
                found |= self.env.company.partner_id if st == '@company' else P.search([('name', '=ilike', st + '%'), ('active', '=', True)])
            if len(found) > 1:
                flagged = found.filtered(flag)
                found = flagged if len(flagged) == 1 else found
            if len(found) == 1:
                return found
            return None                       # the word is there, but no partner or several: never guessed
        return None

    def purchase_parties(self):
        """(mill, buyer, source) for this purchase code. Reads the code name once when nothing is linked yet."""
        self.ensure_one()
        if self.source_sheet_key != 'FOR PURCHASE':
            return self.env['res.partner'], self.env['res.partner'], False
        if not self.mill_partner_id or not self.buyer_partner_id:
            mills, buyers = self._words()
            mill = self.mill_partner_id or self._partner_by_words(self.original_name, mills, lambda p: p.ei_is_supplier_mill)
            buyer = self.buyer_partner_id or self._partner_by_words(self.original_name, buyers, lambda p: p.ei_is_purchase_in)
            vals = {}
            if mill and not self.mill_partner_id:
                vals['mill_partner_id'] = mill.id
            if buyer and not self.buyer_partner_id:
                vals['buyer_partner_id'] = buyer.id
            if vals:
                vals.setdefault('parties_source', self.parties_source or 'code_name')
                self.sudo().with_context(ei_system=True).write(vals)
        return self.mill_partner_id, self.buyer_partner_id, self.parties_source

    def set_purchase_parties(self, mill, buyer):
        """A person on the feeding screen says which mill / buyer this code means; kept on the code with who and when."""
        self.ensure_one()
        if self.source_sheet_key != 'FOR PURCHASE':
            raise UserError(_("%s is not a purchase code.", self.legacy_code))
        vals = {'parties_source': 'user'}
        if mill:
            vals['mill_partner_id'] = mill.id
            if not mill.ei_is_supplier_mill:
                mill.sudo().write({'ei_is_supplier_mill': True})
        if buyer:
            vals['buyer_partner_id'] = buyer.id
            if not buyer.ei_is_purchase_in:
                buyer.sudo().write({'ei_is_purchase_in': True})
        self.sudo().with_context(ei_system=True).write(vals)
        if hasattr(self, 'message_post'):
            self.sudo().message_post(body=_("Purchase code %(c)s: bought from %(m)s by %(b)s (set by %(u)s on the feeding screen).",
                                            c=self.legacy_code, m=self.mill_partner_id.display_name or '-',
                                            b=self.buyer_partner_id.display_name or '-', u=self.env.user.name))
        return True
