"""The six feeding methods against the client's handwritten examples (one sample DA, six ALTERNATIVE workings),
and the controls around a real entry. Customers, codes and parents here are synthetic."""
from decimal import Decimal

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged

from odoo.addons.ei_da_feeding.models import feeding_engine as fe

# fixture: (method, purchase/MTL, sale/MTL, spread/MTL, spread over 4.574 MTL) - from the handwritten sample DA
GOLDEN = [
    ('normal_sale', '268051.41', '270080.81', '2029.40', '9282.48'),
    ('high_profit_sale', '268051.41', '281080.81', '13029.40', '59596.48'),
    ('loss_sale', '268051.41', '261080.81', '-6970.60', '-31883.52'),
    ('sale_at_mill_rate', '268051.41', '271080.81', '3029.40', '13856.48'),
    ('purchase_with_cn', '267064.61', '271080.81', '4016.20', '18370.10'),
    ('direct_no_commission', '229500.00', '230500.00', '1000.00', '4574.00'),
]
PARAMS = {'sales_tax_pct': '18', 'additional_pct': '0.1', 'commission_pct': '1.32', 'cn_amount': '0', 'cn_commission_pct': '1.32'}


@tagged('post_install', '-at_install', 'ei')
class TestFeeding(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ei.approval.policy'].sudo().set_all(True)        # these tests check the second-person controls (policy on)
        mk = lambda login, *gs: cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': login, 'login': login, 'tz': 'Asia/Karachi', 'group_ids': [Command.set([cls.env.ref(g).id for g in gs])]})
        cls.maker = mk('f_maker', 'ei_contract_da.group_ei_contract_staff')
        cls.checker = mk('f_chk', 'ei_contract_da.group_ei_contract_approver')
        cls.over = mk('f_over', 'ei_contract_da.group_ei_da_override', 'ei_contract_da.group_ei_contract_approver')
        cls.acct = mk('f_acct', 'ei_contract_da.group_ei_formula_approver')
        cls.mapper = mk('f_map', 'ei_legacy_master.group_ei_mapping_approver')
        cls.parent = cls.env['res.partner'].create({'name': 'Synthetic Steel Mill'})
        cls.cust = cls.env['res.partner'].create({'name': 'Alpha Traders'})
        cls.other = cls.env['res.partner'].create({'name': 'Beta Metals'})
        cls.prod = cls.env['product.product'].create({'name': 'GI coil 0.5mm', 'uom_id': cls.env.ref('uom.product_uom_ton').id})
        cls.formula = cls.env.ref('ei_contract_da.formula_isl_asml_dealer_net')
        if cls.formula.state == 'draft':
            cls.formula.with_user(cls.acct).action_approve()
        batch = cls.env['ei.import.batch'].sudo().create({'name': 'synthetic'})
        code = lambda c, sheet, name, nick=False: cls.env['ei.legacy.code'].sudo().create({
            'legacy_code': c, 'source_sheet': sheet, 'source_sheet_key': sheet, 'source_row': 1, 'original_name': name,
            'nickname': nick, 'batch_id': batch.id})
        cls.code_alpha = code('9.01', 'CUSTOMER', 'ALPHA TRADERS', 'ALPHA')
        cls.code_gamma = code('9.02', 'CUSTOMER', 'GAMMA MARKET SHOP', 'GAMMA.M')     # verified for Beta Metals: a different name than the paper
        cls.code_new = code('9.03', 'CUSTOMER', 'UNVERIFIED PARTY')
        cls.code_trade = code('19.03', 'FOR PURCHASE', 'MILL ALPHA PUR & SLS', 'MILL ALPHA')
        cls.code_pl = code('17.05', 'PROFIT & LOSS', 'MILL ALPHA P&L')
        cls.code_420 = code('4.20', 'FOR PURCHASE', 'SECURITY DEPOSIT')
        for c, p in ((cls.code_alpha, cls.cust), (cls.code_gamma, cls.other)):
            c.with_context(ei_system_write=True).write({'verification_status': 'approved', 'approved_target_type': 'res_partner',
                                                        'linked_model': 'res.partner', 'linked_res_id': p.id})
        cls.desk = cls.env['ei.feeding.desk'].with_user(cls.maker)
        pkr = cls.env.ref('base.PKR'); pkr.active = True
        if cls.env.company.currency_id != pkr:        # a bare test database keeps its books in USD; the client's company keeps them in PKR
            cls.env['res.currency.rate'].create({'currency_id': pkr.id, 'name': '2020-01-01', 'rate': 280.0, 'company_id': cls.env.company.id})

    def contract(self, currency=None):
        c = self.env['ei.contract'].with_user(self.maker).create({
            'parent_partner_id': self.parent.id, 'contract_ref': 'SYN-1', 'currency_id': (currency or self.env.ref('base.PKR')).id,
            'contract_type': 'commission',
            'line_ids': [Command.create({'product_id': self.prod.id, 'ordered_mtl': 100, 'basic_rate': 229500, 'formula_id': self.formula.id,
                                         'purchase_rate': 268051.41, 'sale_rate': 271080.81,
                                         'param_ids': [Command.create({'key': k, 'value': v}) for k, v in PARAMS.items()]})]})
        self.env['ir.attachment'].sudo().create({'name': 'c.pdf', 'res_model': 'ei.contract', 'res_id': c.id, 'raw': b'x'})
        c.with_user(self.maker).action_review()
        c.with_user(self.checker).action_approve()
        c.with_user(self.maker).action_activate()
        return c

    def new_da(self, c, printed='M/S ALPHA TRADERS'):
        da_id = self.desk.da_create({'contract_id': c.id, 'name': 'SYN-DA-1', 'date': '2026-11-06', 'order_datetime': '2026-11-06 16:03',
                                     'ship_date': '2026-11-06', 'printed_customer': printed})
        self.env['ir.attachment'].sudo().create({'name': 'd.pdf', 'res_model': 'ei.da', 'res_id': da_id, 'raw': b'x'})
        return self.env['ei.da'].browse(da_id)

    def coil(self, d, method, coil='COIL-A', **kw):
        vals = {'contract_line_id': d.contract_id.line_ids.id, 'coil_no': coil, 'grade': 'P', 'weight_kg': '4574.00', 'method': method,
                'basic_rate': '229500', 'sale_offset': {'normal_sale': '-1000', 'high_profit_sale': '10000', 'loss_sale': '-10000'}.get(method, '0'),
                'customer_id': self.cust.id, 'customer_code_id': self.code_alpha.id, 'trade_code_id': self.code_trade.id, 'pl_code_id': self.code_pl.id}
        if method == 'purchase_with_cn':
            vals.update(cn_amount='1000', cn_text='CN 1000 on this coil')
        if method == 'direct_no_commission':
            vals.update(purchase_rate='229500', sale_rate='230500')
        if method == 'loss_sale':
            vals.update(loss_reason='Clearing old stock (synthetic)')
        vals.update(kw)
        return self.env['ei.da.line'].browse(self.desk.save_line(d.id, False, vals)['line_id'])

    # ------------------------------------------------------------------ U01, U02, U16: the six examples, to the cent
    def test_01_practice_matches_the_six_handwritten_examples(self):
        lab = self.desk.lab()
        self.assertEqual(lab['quantity'], '4.574')                                       # 4,574.00 kg = 4.574 MTL exactly
        cards = {c['key']: c for c in lab['cards']}
        for method, purchase, sale, spread, total in GOLDEN:
            c = cards[method]
            self.assertTrue(c['ok'], (method, c.get('error')))
            self.assertEqual((c['purchase_rate'], c['sale_rate'], c['spread_per_mtl'], c['total_spread']), (purchase, sale, spread, total), method)
        steps = {r['key']: r['value'] for r in cards['purchase_with_cn']['rows']}
        self.assertEqual([steps[k] for k in ('sales_tax_18', 'after_sales_tax', 'additional_0_1', 'mill_rate', 'dealer_commission',
                                             'dealer_net_purchase_rate', 'cn_commission', 'net_cn', 'final_net_purchase_rate')],
                         ['41310.00', '270810.00', '270.81', '271080.81', '3029.40', '268051.41', '13.20', '986.80', '267064.61'])
        self.assertNotIn('net_cn', {r['key'] for r in cards['normal_sale']['rows']})    # a CN never appears on a method without one
        self.assertEqual({r['key'] for r in cards['direct_no_commission']['rows']}, {'purchase', 'sale'})   # no commission steps at all
        self.assertEqual(cards['loss_sale']['result'], 'loss')

    def test_02_row_4_is_sale_at_mill_rate_and_purchase_without_commission_is_not_invented(self):
        m = {x['key']: x for x in self.desk.methods()}
        self.assertEqual(m['sale_at_mill_rate']['label'], 'Sale at mill rate')
        self.assertFalse(m['purchase_without_commission']['ready'])
        card = next(c for c in self.desk.lab()['cards'] if c['key'] == 'purchase_without_commission')
        self.assertFalse(card['ok'])
        self.assertNotIn('purchase_rate', card)                                          # no numbers are shown for it
        self.assertEqual(len(m), 7)                                                     # six from the client + the pending one; no 'VA', no seventh rule
        self.assertFalse({'va', 'seventh'} & {k.lower() for k in m})
        d = self.new_da(self.contract())
        with self.assertRaises(UserError):
            self.coil(d, 'purchase_without_commission')

    def test_03_practice_writes_nothing(self):
        models_ = ('account.move', 'account.move.line', 'ei.da', 'ei.da.line', 'ei.contract', 'ir.attachment', 'mail.message')
        before = {m: self.env[m].sudo().search_count([]) for m in models_}
        for _i in range(3):
            self.desk.lab({'basic_rate': '244450', 'weight_kg': '1000'})
        self.assertEqual(before, {m: self.env[m].sudo().search_count([]) for m in models_})

    def test_04_rounding_and_quantity_edges(self):
        self.assertEqual(fe.tons_from_kg('4574'), Decimal('4.574'))
        self.assertEqual(fe.tons_from_kg('1'), Decimal('0.001'))
        with self.assertRaises(fe.FeedingError):
            fe.feed('direct_no_commission', 0, purchase_rate=1, sale_rate=2)
        with self.assertRaises(fe.FeedingError):                                      # a sale offset that wipes out the price
            fe.feed('loss_sale', Decimal('4.574'), steps=self.formula._steps(), basic_rate='229500', params={k: Decimal(str(v)) for k, v in PARAMS.items() if k != 'cn_amount'}, sale_offset='-999999')
        r = fe.feed('direct_no_commission', Decimal('4.574'), purchase_rate='229500', sale_rate='229500')
        self.assertEqual((r['spread_per_mtl'], r['result']), (Decimal('0.00'), 'even'))

    # ------------------------------------------------------------------ real entry
    def test_05_real_coils_use_the_contract_formula_and_keep_their_own_cn(self):
        d = self.new_da(self.contract())
        a = self.coil(d, 'purchase_with_cn', 'COIL-A')
        b = self.coil(d, 'sale_at_mill_rate', 'COIL-B')
        self.assertEqual((a.purchase_rate, a.sale_rate, a.cn_amount), (267064.61, 271080.81, 1000.0))
        self.assertEqual((b.purchase_rate, b.sale_rate, b.cn_amount, b.cn_text), (268051.41, 271080.81, 0.0, False))   # U15
        self.assertEqual((a.mtl, a.spread_per_mtl, a.gross_spread), (4.574, 4016.2, 18370.1))
        self.assertEqual(a.feeding_calc['formula']['code'], 'ISL_ASML_DEALER_NET')
        with self.assertRaises(UserError):
            self.coil(d, 'sale_at_mill_rate', 'COIL-A')                                  # same coil twice on one DA
        d.with_user(self.maker).action_review()
        d.with_user(self.checker).action_approve()
        self.assertEqual(d.state, 'approved')

    def test_06_dates_stay_apart(self):
        d = self.new_da(self.contract())
        self.assertEqual(str(d.date), '2026-11-06')
        self.assertEqual(fields.Datetime.to_string(d.order_datetime), '2026-11-06 11:03:00')   # 16:03 in Karachi, stored in UTC
        self.assertEqual(self.desk.da_load(d.id)['order_datetime'], '2026-11-06 16:03')
        self.assertEqual(str(d.ship_date), '2026-11-06')
        d.write({'date': '2026-11-07'})                                                     # the DA date can be set apart from the printed order time
        self.assertEqual(fields.Datetime.to_string(d.order_datetime), '2026-11-06 11:03:00')

    def test_07_a_printed_customer_that_does_not_match_the_code_blocks_approval(self):
        d = self.new_da(self.contract(), printed='M/S ALPHA TRADERS')
        line = self.coil(d, 'normal_sale', customer_code_id=self.code_gamma.id, customer_id=self.other.id)
        self.assertIn("prints 'M/S ALPHA TRADERS'", line.code_issue)
        d.with_user(self.maker).action_review()
        with self.assertRaises(UserError) as e:
            d.with_user(self.checker).action_approve()
        self.assertIn('9.02', str(e.exception))
        with self.assertRaises(AccessError):
            line.with_user(self.maker).action_authorise_code('looks fine')
        line.with_user(self.over).action_authorise_code('Gamma is the trading name on this account (synthetic)')
        self.assertFalse(line.code_issue)
        d.with_user(self.checker).action_approve()
        self.assertEqual(d.state, 'approved')

    def test_08_an_unverified_or_foreign_code_can_never_be_waved_through(self):
        d = self.new_da(self.contract())
        line = self.coil(d, 'normal_sale', customer_code_id=self.code_new.id)
        self.assertIn('not yet verified', line.code_issue)
        with self.assertRaises(UserError):
            line.with_user(self.over).action_authorise_code('trust me')
        line2 = self.coil(d, 'normal_sale', 'COIL-B', customer_id=self.other.id)
        self.assertIn('belongs to Alpha Traders', line2.code_issue)
        with self.assertRaises(UserError):
            self.coil(d, 'normal_sale', 'COIL-C', customer_code_id=self.code_trade.id)       # a purchase code is not a customer code
        d.with_user(self.maker).action_review()
        with self.assertRaises(UserError):
            d.with_user(self.checker).action_approve()

    def test_09_code_lookup_by_code_name_and_nickname_within_one_list(self):
        s = self.desk.code_search
        self.assertEqual([c['code'] for c in s('trade', '19.03')], ['19.03'])
        self.assertEqual([c['code'] for c in s('customer', 'gamma.m')], ['9.02'])           # nickname
        self.assertEqual([c['code'] for c in s('pl', 'alpha')], ['17.05'])                  # name, P&L list only
        self.assertEqual([c['code'] for c in s('trade', '4.2')], ['4.20'])                  # stays the text 4.20
        self.assertEqual(self.code_420.legacy_code, '4.20')
        sug = s('trade', '', 'M/S MILL ALPHA')
        self.assertTrue(sug and all(c['suggested'] for c in sug))                           # offered, never chosen
        self.assertEqual(self.env['ei.legacy.code'].name_search('MILL ALPHA')[0][0], self.code_trade.id)

    def test_10_a_loss_needs_a_reason_and_another_person(self):
        d = self.new_da(self.contract())
        with self.assertRaises(UserError):
            self.coil(d, 'loss_sale', loss_reason='')
        self.coil(d, 'loss_sale')
        d.with_user(self.maker).action_review()
        with self.assertRaises(AccessError):
            d.with_user(self.maker).action_approve()                                       # U22: not your own
        d.with_user(self.checker).action_approve()

    def test_11_rates_changed_by_hand_after_the_calculation_are_refused(self):
        d = self.new_da(self.contract())
        line = self.coil(d, 'normal_sale')
        line.with_user(self.maker).write({'sale_rate': 290000})
        d.with_user(self.maker).action_review()
        with self.assertRaises(UserError) as e:
            d.with_user(self.checker).action_approve()
        self.assertIn('changed by hand', str(e.exception))

    def test_12_new_entries_are_in_pkr_only_and_an_older_foreign_da_still_shows_its_rate(self):
        """PKR only (client, 11 Nov 2026). A USD record that already exists is left as it is and still explains itself."""
        usd = self.env.ref('base.USD'); usd.active = True
        with self.assertRaises(UserError):
            self.contract(currency=usd)                                                   # no new entry in USD
        old = self.contract()
        self.env.cr.execute("UPDATE ei_contract SET currency_id = %s WHERE id = %s", (usd.id, old.id))      # an older USD contract
        old.invalidate_recordset()
        with self.assertRaises(UserError):
            self.desk.da_create({'contract_id': old.id, 'name': 'SYN-USD'})               # and no new DA against it
        self.assertNotIn(old.id, [c['id'] for c in self.desk.da_list()['contracts']])
        if self.env.company.currency_id != usd:                                           # its existing DAs keep showing the rate they need
            d = self.env['ei.da'].sudo().create({'name': 'SYN-OLD', 'parent_partner_id': self.parent.id, 'contract_id': old.id})
            self.env['res.currency.rate'].search([('currency_id', '=', usd.id)]).unlink()
            d.invalidate_recordset()
            self.assertIn('No USD rate', d.fx_text)

    def test_13_real_entry_refuses_a_formula_the_accountant_has_not_approved(self):
        draft = self.formula.with_user(self.acct).action_new_version()
        f2 = self.env['ei.formula.definition'].browse(draft['res_id'])
        line = self.env['ei.da.line']
        cl = self.contract().line_ids
        cl.with_context(ei_system=True).formula_id = f2
        with self.assertRaises(fe.FeedingError):
            line._feed(cl, {'feeding_method': 'normal_sale', 'basic_rate': 229500, 'weight_kg': 4574})
        self.assertTrue(next(c for c in self.desk.lab()['cards'] if c['key'] == 'normal_sale')['ok'])   # practice still works, labelled

    def test_14_a_contract_cannot_type_a_purchase_rate_its_formula_disagrees_with(self):
        c = self.env['ei.contract'].with_user(self.maker).create({
            'parent_partner_id': self.parent.id, 'contract_ref': 'SYN-2', 'contract_type': 'commission',
            'line_ids': [Command.create({'product_id': self.prod.id, 'ordered_mtl': 10, 'basic_rate': 229500, 'formula_id': self.formula.id,
                                         'purchase_rate': 229500 * 0.9868, 'sale_rate': 271080.81,      # "basic less 1.32%": the old misreading
                                         'param_ids': [Command.create({'key': k, 'value': v}) for k, v in PARAMS.items()]})]})
        self.env['ir.attachment'].sudo().create({'name': 'c.pdf', 'res_model': 'ei.contract', 'res_id': c.id, 'raw': b'x'})
        with self.assertRaises(UserError) as e:
            c.with_user(self.maker).action_review()
        self.assertIn('268051.41', str(e.exception))

    def test_15_feeding_history_and_credit_note_register_show_what_was_saved(self):
        d = self.new_da(self.contract())
        a = self.coil(d, 'purchase_with_cn', 'COIL-A', weight_kg='5120')
        self.coil(d, 'normal_sale', 'COIL-B')
        self.coil(d, 'loss_sale', 'COIL-C')
        self.assertEqual((a.cn_commission, a.net_cn, a.cn_total, a.formula_text), (13.2, 986.8, 5052.42, 'ISL_ASML_DEALER_NET v1'))
        hist = self.env.ref('ei_da_feeding.ei_feeding_history_action')
        rows = self.env['ei.da.line'].with_user(self.maker).search(eval(hist.domain) + [('da_id', '=', d.id)])
        self.assertEqual(len(rows), 3)
        by = {m: (s, r) for m, s, r in self.env['ei.da.line'].with_user(self.maker)._read_group(
            eval(hist.domain) + [('da_id', '=', d.id)], ['feeding_method'], ['gross_spread:sum', '__count'])}
        self.assertEqual(by['normal_sale'][0], 9282.48)
        self.assertEqual(by['loss_sale'][0], -31883.52)
        self.assertEqual(self.env['ei.da.line'].search_count([('da_id', '=', d.id), ('result', '=', 'loss')]), 1)
        reg = self.env.ref('ei_da_feeding.ei_cn_register_action')
        cn = self.env['ei.da.line'].with_user(self.maker).search(eval(reg.domain) + [('da_id', '=', d.id)])
        self.assertEqual(cn.mapped('coil_no'), ['COIL-A'])                 # only the coil with a CN

    # ------------------------------------------------------------------ one screen, three parties, no contract first (11 Nov 2026)
    def parties(self):
        self.parent.sudo().write({'ei_is_supplier_mill': True, 'ei_feeding_formula_id': self.formula.id})
        pin = self.env['res.partner'].search([('name', '=', 'Synthetic Buying Entity')], limit=1) \
            or self.env['res.partner'].create({'name': 'Synthetic Buying Entity', 'ei_is_purchase_in': True})
        return self.parent, pin

    def entry(self, name='SYN-FE-1', sold=True, printed=False):
        supplier, pin = self.parties()
        da_id = self.desk.da_create({'supplier_id': supplier.id, 'purchase_in_id': pin.id, 'sold_out_id': sold and self.cust.id or False,
                                     'name': name, 'date': '2026-11-11', 'printed_customer': printed})
        self.env['ir.attachment'].sudo().create({'name': 'd.pdf', 'res_model': 'ei.da', 'res_id': da_id, 'raw': b'x'})
        d = self.env['ei.da'].browse(da_id)
        return d, self.desk.ensure_line(da_id, self.prod.id)['contract_line_id']

    def test_20_one_entry_without_a_contract_keeps_the_three_parties(self):
        before = self.env['ei.contract'].sudo().search_count([])
        d, cl = self.entry()
        self.assertEqual((d.parent_partner_id, d.purchase_in_id.name, d.sold_out_id), (self.parent, 'Synthetic Buying Entity', self.cust))
        acc = d.contract_id
        self.assertEqual((acc.contract_type, acc.state, acc.currency_id.name, acc.purchase_in_id), ('feeding', 'active', 'PKR', d.purchase_in_id))
        self.assertIn('Not a signed contract', acc.notes)
        d2, cl2 = self.entry('SYN-FE-2')
        self.assertEqual((d2.contract_id, cl2), (acc, cl))                                # one running account and one line per material
        self.assertEqual(self.env['ei.contract'].sudo().search_count([]), before + 1)
        load = self.desk.da_load(d.id)
        self.assertEqual((load['supplier'], load['purchase_in'], load['sold_out']['name'], load['is_feeding'], load['currency']),
                         (self.parent.display_name, 'Synthetic Buying Entity', self.cust.display_name, True, 'PKR'))
        lst = self.desk.da_list()
        self.assertIn(self.parent.id, [p['id'] for p in lst['suppliers']])
        self.assertNotIn(acc.id, [c['id'] for c in lst['contracts']])                     # the account is never offered as a "contract"
        # since 29 Nov 2026 no supplier is asked first: the DA starts bare and takes its mill and buyer from the first purchase code
        bare = self.env['ei.da'].browse(self.desk.da_create({'name': 'SYN-BARE-20'}))
        self.assertFalse(bare.parent_partner_id or bare.contract_id)
        with self.assertRaises(UserError):
            bare.action_review()                                                         # it cannot leave the draft without them

    def test_21_the_foxpro_direct_entry_gives_the_same_amounts(self):
        """Direct purchase and sale, as on the client's FoxPro screen: 4.574 MTL, sale 230,500, purchase 229,500 (synthetic codes)."""
        d, cl = self.entry()
        vals = {'contract_line_id': cl, 'coil_no': 'FX-1', 'weight_kg': '4574', 'method': 'direct_no_commission', 'purchase_rate': '229500',
                'sale_rate': '230500', 'customer_id': self.cust.id, 'customer_code_id': self.code_alpha.id, 'trade_code_id': self.code_trade.id,
                'pl_code_id': self.code_pl.id, 'thickness': '0.50', 'width': '1219'}
        p = self.desk.preview(d.id, vals)
        self.assertEqual((p['sale_total'], p['purchase_total'], p['total_spread'], p['spread_per_mtl'], p['currency']),
                         ('1054307.00', '1049733.00', '4574.00', '1000.00', 'PKR'))
        line = self.env['ei.da.line'].browse(self.desk.save_line(d.id, False, vals)['line_id'])
        self.assertEqual((line.sale_amount, line.purchase_amount, line.gross_spread, line.coil_thickness, line.coil_width),
                         (1054307.0, 1049733.0, 4574.0, '0.50', '1219'))
        self.assertEqual((line.customer_code_id, line.trade_code_id, line.pl_code_id), (self.code_alpha, self.code_trade, self.code_pl))
        self.assertEqual((line.da_parent_id, line.da_purchase_in_id, line.customer_id, line.sold_status), (self.parent, d.purchase_in_id, self.cust, 'sold'))

    def test_22_six_alternatives_and_several_coils_on_one_entry(self):
        d, cl = self.entry()
        base = {'contract_line_id': cl, 'weight_kg': '4574', 'basic_rate': '229500', 'customer_id': self.cust.id, 'customer_code_id': self.code_alpha.id}
        extra = {'normal_sale': {'sale_offset': '-1000'}, 'high_profit_sale': {'sale_offset': '10000'}, 'loss_sale': {'sale_offset': '-10000', 'loss_reason': 'x'},
                 'sale_at_mill_rate': {}, 'purchase_with_cn': {'cn_amount': '1000', 'cn_text': 'CN'}, 'direct_no_commission': {'purchase_rate': '229500', 'sale_rate': '230500'}}
        for i, (method, purchase, sale, spread, _total) in enumerate(GOLDEN):
            self.desk.save_line(d.id, False, dict(base, coil_no='C-%d' % i, method=method, **extra[method]))
        got = {l.feeding_method: (('%.2f' % l.purchase_rate), ('%.2f' % l.sale_rate), ('%.2f' % l.spread_per_mtl)) for l in d.line_ids}
        self.assertEqual(got, {m: (p, s, sp) for m, p, s, sp, _t in GOLDEN})
        self.assertEqual(len(d.line_ids), 6)
        with self.assertRaises(UserError):
            self.desk.save_line(d.id, False, dict(base, coil_no='C-X', method='purchase_without_commission'))    # still waiting for the client's rule
        d.with_user(self.maker).action_review()
        d.with_user(self.checker).action_approve()                                        # no agreed quantity to exceed, no rate note demanded
        self.assertEqual(d.state, 'approved')
        self.assertAlmostEqual(d.contract_id.line_ids.ordered_mtl, 27.444, places=3)      # the account shows what was fed
        self.assertEqual(self.env['account.move'].sudo().search_count([('ref', 'ilike', d.name)]), 0)     # feeding posts nothing to the books

    def test_23_printed_name_belongs_to_purchase_in_and_an_unsold_coil_waits(self):
        d, cl = self.entry('SYN-FE-3', sold=False, printed='M/S SOMEBODY ELSE')
        self.assertFalse(self.desk.da_load(d.id)['sold_out'])
        vals = {'contract_line_id': cl, 'coil_no': 'U-1', 'weight_kg': '1000', 'method': 'direct_no_commission', 'purchase_rate': '100', 'sale_rate': '110'}
        line = self.env['ei.da.line'].browse(self.desk.save_line(d.id, False, vals)['line_id'])
        self.assertEqual(line.sold_status, 'unsold')                                      # saved as a draft: not sold yet, nothing invented
        with self.assertRaises(UserError):
            self.desk.submit(d.id)                                                        # it cannot go on without Sold (OUT)
        self.desk.save_line(d.id, line.id, dict(vals, customer_id=self.cust.id, customer_code_id=self.code_alpha.id))
        self.assertFalse(line.code_issue)                                                 # the code is checked against Sold (OUT), not the printed name
        d.with_user(self.maker).action_review()
        with self.assertRaises(UserError) as e:
            d.with_user(self.checker).action_approve()
        self.assertIn('Purchase (IN)', str(e.exception))                                  # the printed name is compared with Purchase (IN)
        wrong = dict(vals, customer_id=self.cust.id, customer_code_id=self.code_gamma.id)
        self.assertIn('belongs to', self.desk.preview(d.id, wrong)['code_issue'] if d.state == 'draft' else self.env['ei.da.line']._code_problem_for(self.code_gamma, self.cust, False))

    def test_24_an_unsold_coil_and_a_line_without_target_carry_no_phantom_customer(self):
        """Found while filming (12 Nov 2026): an empty customer came to the screen as the text 'res.partner()', which the screen took
        for a chosen Sold (OUT) customer with no name."""
        d, cl = self.entry(sold=False)
        self.desk.save_line(d.id, False, {'contract_line_id': cl, 'coil_no': 'UNSOLD-1', 'weight_kg': '1000', 'method': 'direct_no_commission',
                                          'purchase_rate': '1000', 'sale_rate': '1001'})
        load = self.desk.da_load(d.id)
        self.assertIsNone(load['contract_lines'][0]['target_customer'])
        self.assertIsNone(load['lines'][0]['customer'])
        self.assertIsNone(load['sold_out'])

    def test_25_draft_delete_and_item_size(self):
        d, cl = self.entry('SYN-DEL-1')
        name = d.name
        self.desk.da_delete(d.id)
        self.assertFalse(self.env['ei.da'].search([('name', '=', name)]))
        d2, cl2 = self.entry('SYN-DEL-2')
        d2.with_context(ei_system=True).write({'state': 'under_review'})
        with self.assertRaises(UserError):
            self.desk.da_delete(d2.id)
        sized = self.env['product.product'].create({'name': 'SYN GI COIL 0.50X1219'})
        r = self.desk.ensure_line(d.id if d.exists() else self.entry('SYN-DEL-3')[0].id, sized.id)
        self.assertEqual(r['dims'], {'thickness': '0.50', 'width': '1219'})
        with self.assertRaisesRegex(UserError, 'width 1000'):
            self.desk.save_line(r['da']['id'], False, {'contract_line_id': r['contract_line_id'], 'coil_no': 'SZ-1', 'weight_kg': '1000',
                                                       'method': 'direct_no_commission', 'purchase_rate': '1000', 'sale_rate': '1001',
                                                       'thickness': '0.50', 'width': '1000'})

    # 17 Nov 2026: the three parties are typed and picked from what is already in the system, nothing to tick first
    def test_26_parties_are_typed_and_picked_without_setting_anything_up(self):
        P = self.env['res.partner']
        mill = P.create({'name': 'Synthetic Unticked Mill', 'is_company': True})
        buyer = P.create({'name': 'Synthetic Unticked Buyer', 'is_company': True})
        rows = self.desk.party_search('supplier', 'Unticked Mill')
        self.assertEqual(rows[0]['id'], mill.id)
        self.assertEqual(self.desk.party_take('supplier', rows[0])['id'], mill.id)
        self.assertTrue(mill.ei_is_supplier_mill)                                         # marked for its place by picking it
        da_id = self.desk.da_create({'supplier_id': mill.id, 'purchase_in_id': buyer.id, 'name': 'SYN-PICK-1'})
        self.assertTrue(buyer.ei_is_purchase_in)                                          # no "not set up" refusal
        self.assertEqual(self.env['ei.da'].browse(da_id).parent_partner_id, mill)
        # an old CUSTOMER code with no contact yet becomes the customer at once, named and referenced like the code
        batch = self.env['ei.import.batch'].create({'name': 'TEST pick'})
        code = self.env['ei.legacy.code'].create({'legacy_code': 'T.987', 'source_sheet': 'CUSTOMER', 'source_sheet_key': 'CUSTOMER',
                                                  'source_row': 0, 'original_name': 'SYNTHETIC CODE CUSTOMER', 'batch_id': batch.id})
        row = next(r for r in self.desk.party_search('customer', 'T.987') if r['kind'] == 'code')
        got = self.desk.party_take('customer', row)
        cust = P.browse(got['id'])
        self.assertEqual((cust.name, cust.ref), ('SYNTHETIC CODE CUSTOMER', 'T.987'))
        self.assertFalse([r for r in self.desk.party_search('customer', 'T.987') if r['kind'] == 'code'])   # offered once, as the contact now
        # a name that is nowhere yet is offered as new, and added as it was typed
        new = self.desk.party_search('pin', 'Synthetic Brand New Entity')
        self.assertEqual(new[-1]['kind'], 'new')
        made = P.browse(self.desk.party_take('pin', new[-1])['id'])
        self.assertEqual((made.name, made.ei_is_purchase_in), ('Synthetic Brand New Entity', True))
        self.assertEqual(self.desk.party_take('pin', new[-1])['id'], made.id)           # picking it again does not make a second one

    # 19 Nov 2026 (client video): the same DA number is never entered twice, and a weight typed in the wrong unit is caught
    def test_27_same_da_number_is_offered_not_copied(self):
        d, cl = self.entry('SYN-DUP-1')
        found = self.desk.da_find('syn-dup-1')
        self.assertEqual([x['id'] for x in found], [d.id])                     # found whatever the letter case
        supplier, pin = self.parties()
        with self.assertRaisesRegex(UserError, 'already in the system'):
            self.desk.da_create({'supplier_id': supplier.id, 'purchase_in_id': pin.id, 'name': 'SYN-DUP-1'})
        self.assertEqual(self.env['ei.da'].search_count([('name', '=', 'SYN-DUP-1')]), 1)

    def test_28_a_small_weight_needs_a_confirmation(self):
        d, cl = self.entry('SYN-KG-1')
        line = {'contract_line_id': cl, 'coil_no': 'KG-1', 'method': 'direct_no_commission', 'purchase_rate': '229500', 'sale_rate': '230500'}
        with self.assertRaisesRegex(UserError, 'choose MTL'):
            self.desk.save_line(d.id, False, dict(line, weight_kg='4.574'))     # 4.574 typed as kg: never passed silently
        r = self.desk.save_line(d.id, False, dict(line, weight_kg='4.574', small_weight_ok=True))
        self.assertAlmostEqual(d.line_ids.filtered(lambda l: l.id == r['line_id']).weight_kg, 4.574, places=1)   # kg are kept to 2 decimals
        r = self.desk.save_line(d.id, False, dict(line, coil_no='KG-2', weight_kg='4574'))
        l2 = d.line_ids.filtered(lambda l: l.id == r['line_id'])
        self.assertEqual((l2.weight_kg, l2.mtl), (4574, 4.574))                 # 4,574 kg = 4.574 MTL

    # ------------------------------------------------------------------ 22 Nov 2026: paper optional, many coils, one rate, contract quantity
    def bare(self, name):
        """A DA with no paper attached (the entry() helper attaches one)."""
        supplier, pin = self.parties()
        da_id = self.desk.da_create({'supplier_id': supplier.id, 'purchase_in_id': pin.id, 'sold_out_id': self.cust.id, 'name': name, 'date': '2026-11-22'})
        return self.env['ei.da'].browse(da_id), self.desk.ensure_line(da_id, self.prod.id)['contract_line_id']

    def shared(self, cl, **kw):
        return dict({'contract_line_id': cl, 'method': 'normal_sale', 'basic_rate': '229500', 'sale_offset': '-1000',
                     'customer_id': self.cust.id, 'customer_code_id': self.code_alpha.id, 'trade_code_id': self.code_trade.id,
                     'pl_code_id': self.code_pl.id}, **kw)

    def test_29_the_da_paper_is_optional_and_kept(self):
        self.env['ei.approval.policy'].sudo().set_all(False)
        d, cl = self.bare('SYN-NOPAPER-1')
        self.desk.save_line(d.id, False, dict(self.shared(cl), coil_no='NP-1', weight_kg='4574'))
        r = self.desk.submit(d.id, False)                                   # saved and continued with no paper at all
        self.assertEqual((r['state'], d.attachment_count), ('approved', 0))
        d2, cl2 = self.bare('SYN-NOPAPER-2')
        self.env['ei.approval.policy'].sudo().set_all(True)
        self.desk.save_line(d2.id, False, dict(self.shared(cl2), coil_no='NP-2', weight_kg='4574'))
        self.assertEqual(self.desk.submit(d2.id, False)['state'], 'under_review')      # submitted for approval with no paper
        d3, _cl = self.bare('SYN-PAPER-3')
        r = self.desk.attach(d3.id, 'da.pdf', 'JVBERi0xLjQK', 'application/pdf')
        first = r['attachments'][0]
        self.assertTrue(first['can_remove'])
        r = self.desk.attach(d3.id, 'da-v2.pdf', 'JVBERi0xLjUK', 'application/pdf', first['id'])          # replace
        self.assertEqual([a['name'] for a in r['attachments']], ['da-v2.pdf'])
        viewer = self.env['res.users'].with_context(no_reset_password=True).create({'name': 'f_view', 'login': 'f_view',
                    'group_ids': [Command.set([self.env.ref('ei_legacy_master.group_ei_auditor').id])]})
        with self.assertRaises(AccessError):
            self.env['ei.feeding.desk'].with_user(viewer).detach(d3.id, r['attachments'][0]['id'])      # a read-only person: never
        self.assertIn('replaced by da-v2.pdf', ' '.join(d3.message_ids.mapped('body')))
        self.desk.detach(d3.id, r['attachments'][0]['id'])
        self.assertEqual(d3.attachment_count, 0)

    def test_30_many_coils_are_saved_together_and_never_twice(self):
        d, cl = self.bare('SYN-BULK-20')
        rows = [{'coil_no': 'B-%02d' % i, 'weight_kg': str(4000 + i)} for i in range(1, 21)]
        r = self.desk.save_lines(d.id, self.shared(cl), rows)
        self.assertEqual((r['created'], len(d.line_ids)), (20, 20))
        self.assertEqual(round(d.total_mtl, 3), round(sum(4000 + i for i in range(1, 21)) / 1000, 3))
        l = d.line_ids[0]
        self.assertEqual((l.purchase_rate, l.sale_rate, l.customer_id, l.cn_amount), (268051.41, 270080.81, self.cust, 0.0))
        with self.assertRaisesRegex(UserError, 'already on this DA'):
            self.desk.save_lines(d.id, self.shared(cl), rows)                    # Save pressed twice: nothing is added
        self.assertEqual(len(d.line_ids), 20)
        with self.assertRaisesRegex(UserError, 'typed twice'):
            self.desk.save_lines(d.id, self.shared(cl), [{'coil_no': 'X', 'weight_kg': '4000'}, {'coil_no': 'X', 'weight_kg': '4100'}])
        with self.assertRaisesRegex(UserError, 'Row 2'):
            self.desk.save_lines(d.id, self.shared(cl), [{'coil_no': 'Y-1', 'weight_kg': '4000'}, {'coil_no': 'Y-2', 'weight_kg': ''}])
        self.assertEqual(len(d.line_ids), 20)                                    # all or nothing
        d50, cl50 = self.bare('SYN-BULK-50')
        self.desk.save_lines(d50.id, self.shared(cl50), [{'coil_no': 'F-%02d' % i, 'weight_kg': '5000'} for i in range(50)])
        self.assertEqual((len(d50.line_ids), round(d50.total_mtl, 3)), (50, 250.0))

    def test_31_one_rate_to_selected_coils(self):
        d, cl = self.bare('SYN-RATE-1')
        self.desk.save_lines(d.id, self.shared(cl, basic_rate='230000'), [{'coil_no': 'R-%d' % i, 'weight_kg': '4574'} for i in range(1, 6)])
        cn = self.desk.save_line(d.id, False, dict(self.shared(cl, method='purchase_with_cn', basic_rate='230000'), coil_no='R-CN', weight_kg='4574', sale_offset='0',
                                                   cn_amount='1000', cn_text='CN 1000'))['line_id']
        direct = self.desk.save_line(d.id, False, {'contract_line_id': cl, 'coil_no': 'R-D', 'weight_kg': '4574', 'method': 'direct_no_commission',
                                                   'purchase_rate': '229500', 'sale_rate': '230500', 'customer_id': self.cust.id})['line_id']
        wrong = d.line_ids.filtered(lambda l: l.coil_no in ('R-1', 'R-2', 'R-3'))
        keep = d.line_ids.filtered(lambda l: l.coil_no == 'R-4')
        before = (keep.purchase_rate, keep.sale_rate)
        ids = wrong.ids + [cn, direct]
        p = self.desk.apply_rates(d.id, ids, {'basic_rate': '229500'})
        self.assertEqual((p['count'], p['applied'], [s['coil_no'] for s in p['skipped']]), (4, False, ['R-D']))
        self.assertTrue(all(l.basic_rate == 230000 for l in wrong))             # a preview saves nothing
        r = self.desk.apply_rates(d.id, ids, {'basic_rate': '229500'}, True)
        self.assertTrue(r['applied'])
        self.assertTrue(all((l.basic_rate, l.purchase_rate, l.sale_rate) == (229500, 268051.41, 270080.81) for l in wrong))
        cnl = d.line_ids.filtered(lambda l: l.id == cn)
        self.assertEqual((cnl.basic_rate, cnl.cn_amount, cnl.cn_text), (229500, 1000, 'CN 1000'))      # the coil's own CN is kept
        self.assertEqual((keep.purchase_rate, keep.sale_rate), before)                                  # not selected: untouched
        dl = d.line_ids.filtered(lambda l: l.id == direct)
        self.assertEqual((dl.purchase_rate, dl.sale_rate), (229500, 230500))                          # another kind of rate: untouched
        self.desk.apply_rates(d.id, [direct], {'purchase_rate': '229000', 'sale_rate': '231000'}, True)
        self.assertEqual((dl.purchase_rate, dl.sale_rate), (229000, 231000))

    def test_32_contract_quantity_500_425_75(self):
        d, cl = self.bare('SYN-DEC-1')
        r = self.desk.quota_create(d.id, 'December 2026', '500')
        q = self.env['ei.feeding.quota'].browse(r['quota']['id'])
        self.desk.save_lines(d.id, self.shared(cl), [{'coil_no': 'D-%02d' % i, 'weight_kg': '42500'} for i in range(10)])   # 425 MTL
        s = self.desk.da_load(d.id)['quota']
        self.assertEqual((s['total'], s['entered'], s['remaining']), ('500.000', '425.000', '75.000'))
        d2, cl2 = self.bare('SYN-DEC-2')                       # the supplier's one open contract is linked by itself
        self.assertEqual(d2.quota_id, q)
        self.desk.save_lines(d2.id, self.shared(cl2), [{'coil_no': 'E-%d' % i, 'weight_kg': '10000'} for i in range(5)])      # +50 MTL
        self.assertEqual(self.desk.da_load(d2.id)['quota']['remaining'], '25.000')
        with self.assertRaisesRegex(UserError, 'more than the total'):
            self.desk.save_line(d2.id, False, dict(self.shared(cl2), coil_no='E-OVER', weight_kg='25001'))
        self.desk.save_line(d2.id, False, dict(self.shared(cl2), coil_no='E-FULL', weight_kg='25000'))                       # exactly to 500
        self.assertEqual(self.desk.da_load(d2.id)['quota']['remaining'], '0.000')
        with self.assertRaises(AccessError):                     # staff do not raise the total
            self.desk.quota_adjust(d2.id, q.id, '520', 'extra 20 MTL agreed')
        over = self.env['ei.feeding.desk'].with_user(self.over)
        with self.assertRaisesRegex(UserError, 'why'):
            over.quota_adjust(d2.id, q.id, '520', '')
        over.quota_adjust(d2.id, q.id, '520', 'Mill letter 22 Nov: 20 MTL more')
        self.assertIn('Mill letter 22 Nov', ' '.join(q.message_ids.mapped('body')))
        with self.assertRaisesRegex(UserError, 'cannot be less'):
            over.quota_adjust(d2.id, q.id, '400', 'typo')
        line = d2.line_ids.filtered(lambda l: l.coil_no == 'E-FULL')
        self.desk.delete_line(d2.id, line.id)                    # removing a draft coil gives its quantity back
        self.assertEqual(self.desk.da_load(d2.id)['quota']['remaining'], '45.000')
        self.desk.save_line(d2.id, line.id and False, dict(self.shared(cl2), coil_no='E-EDIT', weight_kg='5000'))
        e = d2.line_ids.filtered(lambda l: l.coil_no == 'E-EDIT')
        self.desk.save_line(d2.id, e.id, dict(self.shared(cl2), coil_no='E-EDIT', weight_kg='45000'))                      # edited up to the total
        self.assertEqual(self.desk.da_load(d2.id)['quota']['remaining'], '0.000')
        with self.assertRaisesRegex(UserError, 'more than the total'):
            self.desk.save_line(d2.id, e.id, dict(self.shared(cl2), coil_no='E-EDIT', weight_kg='45001'))
        d2.with_context(ei_system=True)._sys({'state': 'cancelled'})             # a cancelled DA releases what it used
        q.invalidate_recordset()
        self.assertEqual(q.figures()['entered'], Decimal('425.000'))
        f = q.figures()
        self.assertEqual((f['confirmed'], f['pending'], f['sold']), (Decimal('0.000'), Decimal('425.000'), Decimal('425.000')))

    def test_33_two_choices_commission_or_direct(self):
        """23 Nov 2026: the screen offers Commission based (CN optional) and Direct. A commission coil gives the same numbers as the
        old six methods and is recorded as what it worked out to."""
        d, cl = self.bare('SYN-TWO-1')
        cases = [('C-N', '-1000', None, 'normal_sale', 268051.41, 270080.81), ('C-H', '10000', None, 'high_profit_sale', 268051.41, 281080.81),
                 ('C-M', '0', None, 'sale_at_mill_rate', 268051.41, 271080.81), ('C-CN', '0', '1000', 'purchase_with_cn', 267064.61, 271080.81)]
        for coil, off, cn, method, pur, sale in cases:
            vals = dict(self.shared(cl, method='commission', sale_offset=off), coil_no=coil, weight_kg='4574')
            if cn:
                vals['cn_amount'] = cn                                          # no CN text: it is optional
            p = self.desk.preview(d.id, vals)
            self.assertEqual((p['method'], p['purchase_rate'], p['sale_rate']), (method, '%.2f' % pur, '%.2f' % sale), coil)
            l = self.env['ei.da.line'].browse(self.desk.save_line(d.id, False, vals)['line_id'])
            self.assertEqual((l.feeding_method, l.purchase_rate, l.sale_rate, l.cn_amount), (method, pur, sale, float(cn or 0)), coil)
        loss = dict(self.shared(cl, method='commission', sale_offset='-10000'), coil_no='C-L', weight_kg='4574')
        with self.assertRaisesRegex(UserError, 'below cost'):
            self.desk.save_line(d.id, False, loss)                             # a coil sold below cost still needs a reason
        l = self.env['ei.da.line'].browse(self.desk.save_line(d.id, False, dict(loss, loss_reason='market fell'))['line_id'])
        self.assertEqual((l.feeding_method, l.sale_rate), ('loss_sale', 261080.81))
        r = self.desk.apply_rates(d.id, d.line_ids.filtered(lambda x: x.coil_no == 'C-N').ids, {'method': 'commission', 'sale_offset': '0'}, True)
        self.assertEqual(d.line_ids.filtered(lambda x: x.coil_no == 'C-N').feeding_method, 'sale_at_mill_rate')
        self.assertEqual(self.env['ei.da.line'].browse(d.line_ids.filtered(lambda x: x.coil_no == 'C-CN').id).cn_amount, 1000)

    # ------------------------------------------------------------------ 24 Nov 2026: codes by name, codes that belong together, ask once
    def pairs_setup(self):
        batch = self.env['ei.import.batch'].sudo().create({'name': 'synthetic pairs'})
        mk = lambda c, sheet, name: self.env['ei.legacy.code'].sudo().create({'legacy_code': c, 'source_sheet': sheet, 'source_sheet_key': sheet,
                                                                              'source_row': 1, 'original_name': name, 'batch_id': batch.id})
        return (mk('91.01', 'FOR PURCHASE', 'ALPHA EXPORT PUR & SLS'), mk('97.84', 'PROFIT & LOSS', 'ALPHA EXPORT P&L'),
                mk('91.12', 'FOR PURCHASE', 'BETA EXPORT NEW PUR & SLS'), mk('97.99', 'PROFIT & LOSS', 'BETA EXPORT NEW P&L'))

    def test_34_purchase_and_pl_codes_that_belong_together(self):
        ta, pa, tb, pb = self.pairs_setup()
        Pair = self.env['ei.code.pair']
        Pair.with_user(self.mapper).action_suggest()                              # suggestions from the names change nothing yet
        sug = Pair.search([('state', '=', 'suggested'), ('trade_code_id', 'in', (ta | tb).ids)])
        self.assertEqual(sorted((p.trade_code_id.legacy_code, p.pl_code_id.legacy_code) for p in sug), [('91.01', '97.84'), ('91.12', '97.99')])
        d, cl = self.bare('SYN-PAIR-1')
        self.assertEqual(self.desk.check_codes(d.id, {'trade_code_id': ta.id, 'pl_code_id': pb.id})['status'], 'unverified')
        with self.assertRaises(AccessError):
            sug.with_user(self.maker).action_approve()                           # staff do not decide accounting pairs
        sug.with_user(self.mapper).action_approve()
        r = self.desk.check_codes(d.id, {'trade_code_id': ta.id, 'pl_code_id': pb.id})
        self.assertEqual(r['status'], 'mismatch')
        self.assertIn('91.01 ALPHA EXPORT PUR & SLS goes with P&L 97.84 ALPHA EXPORT P&L', r['message'])
        self.assertEqual([x['code'] for x in r['pl']], ['97.84'])
        self.assertEqual(self.desk.check_codes(d.id, {'trade_code_id': ta.id, 'pl_code_id': pa.id})['status'], 'ok')
        # a coil with the wrong pair saves as a draft but cannot be submitted
        lid = self.desk.save_line(d.id, False, dict(self.shared(cl, trade_code_id=ta.id, pl_code_id=pb.id), coil_no='PR-1', weight_kg='4574'))['line_id']
        self.assertIn('goes with', self.desk.da_load(d.id)['lines'][0]['pair_issue'])
        with self.assertRaisesRegex(UserError, 'goes with'):
            self.desk.submit(d.id, False)
        with self.assertRaises(AccessError):
            self.desk.allow_pair(d.id, lid, 'mill letter')                       # staff cannot allow it
        self.env['ei.feeding.desk'].with_user(self.checker).allow_pair(d.id, lid, 'Mill letter: this coil is booked to the other P&L')
        self.assertEqual(self.desk.da_load(d.id)['lines'][0]['pair_issue'], '')
        self.assertEqual(self.desk.submit(d.id, False)['state'], 'under_review')
        # a pair used on a coil that is not in the list is put there for the accountant
        d2, cl2 = self.bare('SYN-PAIR-2')
        self.desk.save_line(d2.id, False, dict(self.shared(cl2), coil_no='PR-2', weight_kg='4574'))
        used = Pair.search([('trade_code_id', '=', self.code_trade.id), ('pl_code_id', '=', self.code_pl.id)])
        self.assertTrue(used and used.uses >= 1 and used.state in ('suggested', 'proposed'))      # counted, never approved by use alone
        self.desk.save_line(d2.id, False, dict(self.shared(cl2, trade_code_id=self.code_trade.id, pl_code_id=pa.id), coil_no='PR-3', weight_kg='4574'))
        self.assertEqual(Pair.search([('trade_code_id', '=', self.code_trade.id), ('pl_code_id', '=', pa.id)]).state, 'proposed')   # a new pair: to confirm

    def test_35_parties_once_and_codes_by_themselves(self):
        ta, pa, tb, pb = self.pairs_setup()
        supplier, pin = self.parties()
        self.env['ei.code.pair'].sudo().create({'trade_code_id': ta.id, 'pl_code_id': pa.id, 'supplier_id': supplier.id, 'state': 'approved'})
        d, cl = self.bare('SYN-ONCE-1')
        auto = self.desk.da_load(d.id)['auto_codes']
        self.assertEqual((auto['customer_code']['code'], auto['trade_code']['code'], auto['pl_code']['code']), ('9.01', '91.01', '97.84'))
        vals = dict(self.shared(cl), coil_no='ON-1', weight_kg='4574'); vals.pop('customer_id')
        l = self.env['ei.da.line'].browse(self.desk.save_line(d.id, False, vals)['line_id'])
        self.assertEqual(l.customer_id, self.cust)                              # the coil takes Sold To from the DA
        l2 = self.env['ei.da.line'].browse(self.desk.save_line(d.id, False, dict(self.shared(cl, customer_id=self.other.id), coil_no='ON-2', weight_kg='4574'))['line_id'])
        # Sold To changed on the draft: coils sold to the old customer follow; a coil changed on purpose keeps its own
        self.desk.da_set_sold_out(d.id, {'kind': 'partner', 'id': self.other.id}, 'all')
        self.assertEqual((d.sold_out_id, l.customer_id, l.customer_code_id, l2.customer_id), (self.other, self.other, self.env['ei.legacy.code'], self.other))
        d3, cl3 = self.bare('SYN-ONCE-3')
        l3 = self.env['ei.da.line'].browse(self.desk.save_line(d3.id, False, dict(self.shared(cl3), coil_no='ON-3', weight_kg='4574'))['line_id'])
        self.desk.da_set_sold_out(d3.id, {'kind': 'partner', 'id': self.other.id}, 'new')
        self.assertEqual((d3.sold_out_id, l3.customer_id), (self.other, self.cust))

    def test_36_item_not_chosen_is_said_plainly(self):
        d, cl = self.bare('SYN-ITEM-1')
        with self.assertRaisesRegex(UserError, r'Choose the item \(material\)'):
            self.desk.save_line(d.id, False, dict(self.shared(cl), contract_line_id=False, coil_no='IT-1', weight_kg='4574'))
        self.assertIn('Choose the item (material)', self.desk.preview(d.id, dict(self.shared(cl), contract_line_id=False, weight_kg='4574'))['error'])
        sized = self.env['product.product'].create({'name': 'SYN GP 1.50X1219', 'uom_id': self.env.ref('uom.product_uom_ton').id})
        rows = self.desk.product_search('SYN GP 1.50X1219 (P)')
        self.assertTrue(any(r.get('similar') and r['id'] == sized.id for r in rows))  # offered to click, never taken by Enter
        self.assertTrue(any(r.get('kind') == 'new' for r in rows))

    def test_37_a_da_number_one_letter_off_is_flagged(self):
        d, cl = self.bare('SYN-40038934NOV')
        supplier, pin = self.parties()
        self.assertEqual([x['name'] for x in self.desk.da_similar('SYN-40038934NV', supplier.id)], ['SYN-40038934NOV'])
        self.bare('SYN-1670061')
        self.assertEqual(self.desk.da_similar('SYN-1670062', supplier.id), [])   # the mill's next DA is not a typing slip

    # ------------------------------------------------------------------ 25 Nov 2026: edit details, signed rates, typed sale rate
    def test_38_edit_details_size_and_signed_rates(self):
        d, cl = self.bare('SYN-EDIT-1')
        sized = self.env['product.product'].create({'name': 'SYN GP 0.50X1219', 'uom_id': self.env.ref('uom.product_uom_ton').id})
        cl = self.desk.ensure_line(d.id, sized.id)['contract_line_id']
        base = dict(self.shared(cl), coil_no='ED-1', weight_kg='5600', thickness='0.50', width='1219', grade='SEC')
        lid = self.desk.save_line(d.id, False, base)['line_id']
        l = self.env['ei.da.line'].browse(lid)
        self.assertEqual((l.mtl, l.coil_grade, l.coil_thickness, l.coil_width), (5.6, 'SEC', '0.50', '1219'))           # 5.600 MTL = 5,600 kg
        with self.assertRaisesRegex(UserError, 'write why'):
            self.desk.save_line(d.id, lid, dict(base, width='1250'))                                                 # size off the item: a reason first
        self.desk.save_line(d.id, lid, dict(base, width='1250', size_note='Mill cut this coil to 1250 (paper)'))
        self.assertEqual((l.coil_width, l.size_note, l.product_id), ('1250', 'Mill cut this coil to 1250 (paper)', sized))   # the item stays
        for off, sale in (('-1000', 270080.81), ('10000', 281080.81), ('-10000', 261080.81), ('1000', 272080.81)):
            vals = dict(base, width='1219', sale_offset=off, loss_reason='market' if off == '-10000' else '')
            self.desk.save_line(d.id, lid, vals)
            self.assertEqual((l.sale_offset, l.sale_rate, l.coil_no, l.mtl), (float(off), sale, 'ED-1', 5.6), off)    # sign kept, coil unchanged
        self.assertFalse(l.size_note)                                                                                 # back to the item's size: no reason kept
        with self.assertRaisesRegex(UserError, 'sale rate is typed'):
            self.desk.save_line(d.id, lid, dict(base, sale_typed=True, sale_rate='271500'))
        self.desk.save_line(d.id, lid, dict(base, sale_typed=True, sale_rate='271500', rate_note='Agreed with the buyer on the phone'))
        self.assertEqual((l.sale_rate, l.sale_typed, l.rate_note), (271500, True, 'Agreed with the buyer on the phone'))
        # an item whose name holds "10000" never turns into a rate
        named = self.env['product.product'].create({'name': 'SYN GP 0.50X1219 10000 CSAH (P)', 'uom_id': self.env.ref('uom.product_uom_ton').id})
        cl2 = self.desk.ensure_line(d.id, named.id)['contract_line_id']
        l2 = self.env['ei.da.line'].browse(self.desk.save_line(d.id, False, dict(self.shared(cl2), coil_no='ED-2', weight_kg='5600'))['line_id'])
        self.assertEqual((l2.sale_offset, l2.sale_rate), (-1000.0, 270080.81))

    def test_39_a_minus_1000_adjustment_goes_only_to_the_selected_draft_coils(self):
        d, cl = self.bare('SYN-NEG-1')
        self.desk.save_lines(d.id, self.shared(cl, basic_rate='229500', sale_offset='0'), [{'coil_no': 'N-%d' % i, 'weight_kg': '4574'} for i in range(1, 5)])
        sel = d.line_ids.filtered(lambda l: l.coil_no in ('N-1', 'N-3'))
        rest = d.line_ids - sel
        before = [(l.purchase_rate, l.sale_rate, l.sale_offset) for l in rest]
        r = self.desk.apply_rates(d.id, sel.ids, {'basic_rate': '229500', 'sale_offset': '-1000'}, True)
        self.assertTrue(r['applied'])
        self.assertTrue(all((l.sale_offset, l.sale_rate, l.purchase_rate) == (-1000, 270080.81, 268051.41) for l in sel))
        self.assertEqual([(l.purchase_rate, l.sale_rate, l.sale_offset) for l in rest], before)       # not selected: untouched
        self.assertTrue(all(l.sale_rate == 271080.81 for l in rest))

    # ------------------------------------------------------------------ 29 Nov 2026: DATE + DA NO only; the codes carry the parties
    def _foxpro_codes(self):
        """Synthetic stand-ins for the client's purchase codes and words (the real ones ship in the private package only)."""
        import json
        self.env['ir.config_parameter'].sudo().set_str('ei_da_feeding.purchase_code_words', json.dumps({
            'mills': [[r'\bZETA\b', ['ZETA STEEL']], [r'\bOMEGA\b', ['OMEGA STEEL']]], 'buyers': [[r'\bHOMECO\b', ['@company']]]}))
        batch = self.env['ei.import.batch'].sudo().create({'name': 'synthetic 29 nov'})
        mk = lambda c, sheet, name: self.env['ei.legacy.code'].sudo().create({
            'legacy_code': c, 'source_sheet': sheet, 'source_sheet_key': sheet, 'source_row': 2, 'original_name': name, 'batch_id': batch.id})
        mill = self.env['res.partner'].create({'name': 'ZETA STEEL MILLS LIMITED', 'is_company': True})
        buyer = self.env.company.partner_id
        mill.write({'ei_feeding_formula_id': self.formula.id, 'ei_is_supplier_mill': True})
        return mill, buyer, mk('95.81', 'FOR PURCHASE', 'ZETA HOMECO PUR & SLS'), mk('94.81', 'FOR PURCHASE', 'OMEGA HOMECO PUR & SLS'), \
            mk('95.82', 'FOR PURCHASE', 'ZETA NOBODY PUR & SLS')

    def test_40_da_with_date_and_number_only_the_purchase_code_gives_mill_and_buyer(self):
        mill, buyer, c_zeta, c_omega, c_unknown_buyer = self._foxpro_codes()
        self.env['res.partner'].create({'name': 'OMEGA STEEL LIMITED', 'is_company': True})
        da_id = self.desk.da_create({'name': 'SYN-4003-NO', 'date': '2026-11-26'})
        d = self.env['ei.da'].browse(da_id)
        self.assertFalse(d.parent_partner_id or d.contract_id)                        # no Supplier / Purchased By asked
        self.assertEqual(self.desk.purchase_parties(c_zeta.id)['mill']['id'], mill.id)
        item = self.env['product.product'].create({'name': 'SYN LC 1.20X1219-2000 (P)', 'uom_id': self.env.ref('uom.product_uom_ton').id})
        r = self.desk.ensure_line(da_id, item.id)
        self.assertEqual((r['contract_line_id'], r['dims']), (False, {'thickness': '1.20', 'width': '1219'}))
        base = {'product_id': item.id, 'weight_kg': '5670', 'method': 'commission', 'basic_rate': '210000', 'sale_offset': '-2000',
                'customer_code_id': self.code_alpha.id, 'trade_code_id': c_zeta.id, 'pl_code_id': self.code_pl.id, 'grade': 'PRIME',
                'thickness': '1.20', 'width': '1219', 'd1': '5000', 'd2': 'CN200', 'gst_code': '0.00', 'sales_date': '2026-11-26',
                'due_date': '2026-12-15', 'segment': 'A'}
        pv = self.desk.preview(da_id, base)
        self.assertTrue(pv['ok'], pv.get('error'))                                   # Commission based works before the DA knows its mill
        lid = self.desk.save_line(da_id, False, base)['line_id']
        l = self.env['ei.da.line'].browse(lid)
        self.assertEqual((d.parent_partner_id, d.purchase_in_id, d.contract_id.contract_type), (mill, buyer, 'feeding'))
        self.assertEqual((l.coil_no, l.mtl, l.customer_id, d.sold_out_id), (False, 5.67, self.cust, self.cust))   # coil no optional; Sold OUT = sales code
        self.assertEqual((l.d1, l.d2, l.gst_code, fields.Date.to_string(l.sales_date), fields.Date.to_string(l.due_date), l.segment),
                         ('5000', 'CN200', '0.00', '2026-11-26', '2026-12-15', 'A'))
        self.assertEqual((l.sale_offset, l.sale_rate, l.purchase_rate), (-2000.0, 246047.8, 245275.8))    # 210000 x 1.18 x 1.001 - 2000; less 1.32%
        self.assertTrue(l.line_ref)
        # a second coil without a coil number either, 10 days' term: due = sales date + 10
        l2 = self.env['ei.da.line'].browse(self.desk.save_line(da_id, False, dict(base, due_date='', pay_term_days=10, weight_kg='4574'))['line_id'])
        self.assertEqual((l2.coil_no, fields.Date.to_string(l2.due_date), l2.pay_term_days), (False, '2026-12-06', 10))
        # a purchase code of another mill on this DA is refused in plain words
        with self.assertRaisesRegex(UserError, 'bought from'):
            self.desk.save_line(da_id, False, dict(base, trade_code_id=c_omega.id))
        # Edit DA No: the coils stay; a number already in the system is refused
        self.desk.da_rename(da_id, 'SYN-4003-NOV')
        self.assertEqual((d.name, len(d.line_ids)), ('SYN-4003-NOV', 2))
        other = self.desk.da_create({'name': 'SYN-OTHER-29', 'date': '2026-11-26'})
        with self.assertRaisesRegex(UserError, 'already in the system'):
            self.desk.da_rename(other, 'SYN-4003-NOV')
        # Edit details: the item's description for this coil is kept; the item itself is not renamed
        self.desk.save_line(da_id, lid, dict(base, material_desc='SYN LC 1.20X1219 PRIME (corrected)'))
        self.assertEqual((l.material_desc, l.product_id.name), ('SYN LC 1.20X1219 PRIME (corrected)', 'SYN LC 1.20X1219-2000 (P)'))
        # a purchase code whose buyer is not known is asked for, never guessed
        d3 = self.desk.da_create({'name': 'SYN-29-UNK', 'date': '2026-11-26'})
        with self.assertRaisesRegex(UserError, 'does not know which'):
            self.desk.save_line(d3, False, dict(base, trade_code_id=c_unknown_buyer.id))

    def test_41_a_feeding_line_without_formula_takes_the_mills_approved_formula(self):
        mill = self.env['res.partner'].create({'name': 'SYN MILL NO FORMULA YET', 'is_company': True})
        acc = self.env['ei.contract']._feeding_account(mill, self.env.company.partner_id)
        line = acc._feeding_line(self.prod)
        self.assertFalse(line.formula_id)                            # opened before the accountant set the mill's formula
        mill.write({'ei_feeding_formula_id': self.formula.id})
        self.assertEqual(self.env['ei.da.line']._formula_for(line), self.formula)   # Commission based is no longer greyed out
        self.assertEqual(line.cost_class, 'commission')
